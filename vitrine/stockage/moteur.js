/* Moteur de la démo de stockage : valorisation d'un stockage de gaz par programmation dynamique
 * sur un treillis (facteur de prix OU discrétisé x stock), entièrement dans le navigateur.
 *
 * Modèle (identique à gas_storage.market, dépôt gas-storage-optimal-switching) :
 *   S_m = F_m * exp(Y_m - nu_m),  Y_{m+1} = a Y_m + s Z,  a = exp(-kappa dt),
 *   s = sigma * sqrt((1 - a^2) / (2 kappa)),  pas journalier dt = 1/365,
 *   nu_m = log E[exp(Y_m)] calculé sur le treillis, donc E[S_m] = F_m exactement.
 * Installation en unités normalisées (capacité utile = 1), débits en jours pour remplir / vider,
 * coûts variables en $/MMBtu, fuel en fraction de l'injecté, opérations dans [debut, fin),
 * gaz restant à la fin valorisé 0, pas de coût de changement de régime.
 *
 * Grille de stock alignée sur les volumes journaliers (L = ppcm(jours_inj, jours_sout)) : les
 * transitions de stock sont exactes, seule la dimension prix est discrétisée.
 *
 * Fonctionne dans le navigateur (window.MoteurStockage) et sous Node (module.exports).
 */
(function (racine) {
  "use strict";

  const JOUR_MS = 86400000;

  function erf(x) {
    // Abramowitz & Stegun 7.1.26, erreur absolue < 1.5e-7
    const sgn = x < 0 ? -1 : 1;
    x = Math.abs(x);
    const t = 1 / (1 + 0.3275911 * x);
    const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
    return sgn * y;
  }
  const Phi = (x) => 0.5 * (1 + erf(x / Math.SQRT2));

  function pgcd(a, b) { while (b) { [a, b] = [b, a % b]; } return a; }
  const ppcm = (a, b) => a / pgcd(a, b) * b;

  function dateUTC(iso) { const [y, m, d] = iso.split("-").map(Number); return Date.UTC(y, m - 1, d); }
  function isoDe(ms) { return new Date(ms).toISOString().slice(0, 10); }

  /** Courbe forward mensuelle stylisée : niveau + ecart/2 * cos(2 pi (mois - janvier) / 12).
   *  ecart = écart janvier - juillet ($/MMBtu). Retourne [{mois: "AAAA-MM", prix}]. */
  function courbeStylisee(dateVal, nMois, niveau, ecart) {
    const d = new Date(dateUTC(dateVal));
    const out = [];
    for (let k = 0; k < nMois; k++) {
      const y = d.getUTCFullYear() + Math.floor((d.getUTCMonth() + k) / 12);
      const mo = (d.getUTCMonth() + k) % 12;  // 0 = janvier
      out.push({ mois: `${y}-${String(mo + 1).padStart(2, "0")}`,
                 prix: niveau + ecart / 2 * Math.cos(2 * Math.PI * mo / 12) });
    }
    return out;
  }

  /** Prix forward de chaque jour m = 0..M (constant par mois) et indice du contrat. */
  function journalier(courbe, dateVal, M) {
    const t0 = dateUTC(dateVal);
    const idx = new Map(courbe.map((c, k) => [c.mois, k]));
    const F = new Float64Array(M + 1), contrat = new Int32Array(M + 1);
    for (let m = 0; m <= M; m++) {
      const cle = isoDe(t0 + m * JOUR_MS).slice(0, 7);
      const k = idx.has(cle) ? idx.get(cle) : (cle < courbe[0].mois ? 0 : courbe.length - 1);
      F[m] = courbe[k].prix; contrat[m] = k;
    }
    return { F, contrat };
  }

  /** Matrice de transition journalière du facteur OU sur la grille y (bande). */
  function transition(y, a, s) {
    const n = y.length, h = y[1] - y[0];
    const lo = new Int32Array(n), hi = new Int32Array(n), P = [];
    for (let i = 0; i < n; i++) {
      const mu = a * y[i];
      let j0 = Math.max(0, Math.floor((mu - 7 * s - y[0]) / h));
      let j1 = Math.min(n - 1, Math.ceil((mu + 7 * s - y[0]) / h));
      if (j1 <= j0) { j0 = Math.max(0, j0 - 1); j1 = Math.min(n - 1, j0 + 2); }
      const p = new Float64Array(j1 - j0 + 1);
      let prec = 0;
      for (let j = j0; j <= j1; j++) {
        const cdf = j === j1 ? 1 : Phi((y[j] + h / 2 - mu) / s);
        p[j - j0] = cdf - prec; prec = cdf;
      }
      lo[i] = j0; hi[i] = j1; P.push(p);
    }
    return { lo, hi, P };
  }

  function preparer(p) {
    const dt = 1 / 365;
    const t0 = dateUTC(p.dateVal), tD = dateUTC(p.debut), tF = dateUTC(p.fin);
    const M = Math.round((tF - t0) / JOUR_MS), mDebut = Math.round((tD - t0) / JOUR_MS);
    if (!(mDebut >= 0 && mDebut < M)) throw new Error("il faut dateVal <= debut < fin");
    const { F, contrat } = journalier(p.courbe, p.dateVal, M);
    const L = ppcm(p.joursInj, p.joursSout);
    return { dt, M, mDebut, F, contrat, L, ki: L / p.joursInj, kw: L / p.joursSout,
             disc: Math.exp(-p.r * dt) };
  }

  /** Valeur intrinsèque : DP exacte sur la courbe déterministe, plan et deltas exacts. */
  function intrinseque(p, g) {
    g = g || preparer(p);
    const { M, mDebut, F, L, ki, kw, disc, contrat } = g;
    let V = new Float64Array(L + 1);
    const pol = new Int8Array((M - mDebut) * (L + 1));
    for (let m = M - 1; m >= mDebut; m--) {
      const W = new Float64Array(L + 1), S = F[m], o = (m - mDebut) * (L + 1);
      for (let n = 0; n <= L; n++) {
        let best = disc * V[n], act = 0;
        const ni = Math.min(L, n + ki), vi = (ni - n) / L;
        const qi = -vi * (S * (1 + p.fuel) + p.coutInj) + disc * V[ni];
        if (ni > n && qi > best) { best = qi; act = -1; }
        const nw = Math.max(0, n - kw), vw = (n - nw) / L;
        const qw = vw * (S - p.coutSout) + disc * V[nw];
        if (nw < n && qw > best) { best = qw; act = 1; }
        W[n] = best; pol[o + n] = act;
      }
      V = W;
    }
    const n0 = Math.round(p.C0 * L);
    const valeur = V[n0] * Math.pow(disc, mDebut);
    // plan et deltas (théorème de l'enveloppe : volume net actualisé du mois)
    const stock = new Float64Array(M + 1), action = new Int8Array(M);
    const deltas = new Float64Array(p.courbe.length);
    let n = n0;
    for (let m = 0; m < M; m++) {
      stock[m] = n / L;
      if (m < mDebut) continue;
      const act = pol[(m - mDebut) * (L + 1) + n];
      const nn = act === -1 ? Math.min(L, n + ki) : act === 1 ? Math.max(0, n - kw) : n;
      const dc = (nn - n) / L;
      deltas[contrat[m]] += Math.pow(disc, m) * (dc > 0 ? -dc * (1 + p.fuel) : -dc);
      action[m] = act; n = nn;
    }
    stock[M] = n / L;
    return { valeur, stock, action, deltas };
  }

  /** Valeur totale (intrinsèque + extrinsèque) sur le treillis, politique optimale, distribution
   *  du stock et deltas par contrat (enveloppe : volume net actualisé pondéré par S/F). */
  function valoriser(p) {
    const g = preparer(p);
    const { dt, M, mDebut, F, contrat, L, ki, kw, disc } = g;
    // grille du facteur : +- largeur écarts-types stationnaires, pas <= pasRel x l'écart-type
    // journalier (un pas plus grossier surestime la valeur quand kappa est faible)
    const largeur = p.largeur || 5, pasRel = p.pasRel || 0.5;
    const kappa = p.kappa, sigma = Math.max(p.sigma, 1e-6);
    const a = Math.exp(-kappa * dt), s = sigma * Math.sqrt((1 - a * a) / (2 * kappa));
    const W = largeur * sigma / Math.sqrt(2 * kappa);
    let ny = p.ny || 2 * Math.ceil(W / (pasRel * s)) + 1;
    ny = Math.max(41, Math.min(p.nyMax || 301, ny + ((ny + 1) % 2)));
    const h = 2 * W / (ny - 1);
    const y = new Float64Array(ny);
    for (let i = 0; i < ny; i++) y[i] = -W + i * h;
    const i0 = (ny - 1) / 2;
    const T = transition(y, a, s);
    const NC = L + 1;

    // nu_m = log E[exp(Y_m)] sur le treillis (marginale de Y depuis Y_0 = 0)
    const nu = new Float64Array(M + 1), ey = y.map(Math.exp);
    let q = new Float64Array(ny); q[i0] = 1;
    for (let m = 0; m <= M; m++) {
      let e = 0; for (let i = 0; i < ny; i++) e += q[i] * ey[i];
      nu[m] = Math.log(e);
      if (m === M) break;
      const q2 = new Float64Array(ny);
      for (let i = 0; i < ny; i++) if (q[i] > 0) {
        const pi = T.P[i], lo = T.lo[i];
        for (let k = 0; k < pi.length; k++) q2[lo + k] += q[i] * pi[k];
      }
      q = q2;
    }
    const prix = (m, i) => F[m] * Math.exp(y[i] - nu[m]);

    // espérance conditionnelle E[V_{m+1}(Y_{m+1}, n) | Y_m = y_i], tableau [i * NC + n]
    function esperance(V, cols) {
      const E = new Float64Array(ny * NC);
      for (let i = 0; i < ny; i++) {
        const pi = T.P[i], lo = T.lo[i], o = i * NC;
        for (let k = 0; k < pi.length; k++) {
          const w = pi[k], ok = (lo + k) * NC;
          if (cols) { for (const n of cols) E[o + n] += w * V[ok + n]; }
          else for (let n = 0; n < NC; n++) E[o + n] += w * V[ok + n];
        }
      }
      return E;
    }

    // passe arrière
    const nAct = M - mDebut;
    const pol = new Int8Array(nAct * ny * NC);
    let V = new Float64Array(ny * NC);  // terminal = 0
    for (let m = M - 1; m >= mDebut; m--) {
      const E = esperance(V), Wn = new Float64Array(ny * NC), o0 = (m - mDebut) * ny * NC;
      for (let i = 0; i < ny; i++) {
        const S = prix(m, i), ci = -(S * (1 + p.fuel) + p.coutInj), cw = S - p.coutSout, o = i * NC;
        for (let n = 0; n < NC; n++) {
          let best = disc * E[o + n], act = 0;
          const ni = Math.min(L, n + ki);
          if (ni > n) { const qi = (ni - n) / L * ci + disc * E[o + ni]; if (qi > best) { best = qi; act = -1; } }
          const nw = Math.max(0, n - kw);
          if (nw < n) { const qw = (n - nw) / L * cw + disc * E[o + nw]; if (qw > best) { best = qw; act = 1; } }
          Wn[o + n] = best; pol[o0 + o + n] = act;
        }
      }
      V = Wn;
    }
    // attente avant le début : seule la colonne du stock initial est atteignable
    const n0 = Math.round(p.C0 * L);
    for (let m = mDebut - 1; m >= 0; m--) {
      const E = esperance(V, [n0]), Wn = new Float64Array(ny * NC);
      for (let i = 0; i < ny; i++) Wn[i * NC + n0] = disc * E[i * NC + n0];
      V = Wn;
    }
    const valeur = V[i0 * NC + n0];

    // passe avant : distribution de (Y, stock) sous la politique optimale
    const deltas = new Float64Array(p.courbe.length);
    const stockMoy = new Float64Array(M + 1), stockQ10 = new Float64Array(M + 1), stockQ90 = new Float64Array(M + 1);
    const volInj = new Float64Array(p.courbe.length), volSout = new Float64Array(p.courbe.length);
    let D = new Float64Array(ny * NC); D[i0 * NC + n0] = 1;
    let df = 1, verif = 0;
    const marg = new Float64Array(NC);
    for (let m = 0; m <= M; m++) {
      marg.fill(0);
      for (let i = 0; i < ny; i++) for (let n = 0; n < NC; n++) marg[n] += D[i * NC + n];
      let moy = 0, cum = 0, q10 = -1, q90 = -1;
      for (let n = 0; n < NC; n++) {
        moy += marg[n] * n; cum += marg[n];
        if (q10 < 0 && cum >= 0.1 - 1e-12) q10 = n;
        if (q90 < 0 && cum >= 0.9 - 1e-12) q90 = n;
      }
      stockMoy[m] = moy / L; stockQ10[m] = q10 / L; stockQ90[m] = q90 / L;
      if (m === M) break;
      let Dm = D;
      if (m >= mDebut) {
        Dm = new Float64Array(ny * NC);
        const o0 = (m - mDebut) * ny * NC, k = contrat[m];
        for (let i = 0; i < ny; i++) {
          const S = prix(m, i), r = S / F[m], o = i * NC;
          for (let n = 0; n < NC; n++) {
            const w = D[o + n]; if (w === 0) continue;
            const act = pol[o0 + o + n];
            const nn = act === -1 ? Math.min(L, n + ki) : act === 1 ? Math.max(0, n - kw) : n;
            Dm[o + nn] += w;
            if (nn !== n) {
              const dc = (nn - n) / L;
              deltas[k] += w * df * (dc > 0 ? -dc * (1 + p.fuel) : -dc) * r;
              verif += w * df * (dc > 0 ? -dc * (S * (1 + p.fuel) + p.coutInj) : -dc * (S - p.coutSout));
              if (dc > 0) volInj[k] += w * dc; else volSout[k] -= w * dc;
            }
          }
        }
      }
      // diffusion du prix
      const D2 = new Float64Array(ny * NC);
      for (let i = 0; i < ny; i++) {
        const pi = T.P[i], lo = T.lo[i], o = i * NC;
        for (let n = 0; n < NC; n++) {
          const w = Dm[o + n]; if (w === 0) continue;
          for (let kk = 0; kk < pi.length; kk++) D2[(lo + kk) * NC + n] += w * pi[kk];
        }
      }
      D = D2; df *= disc;
    }

    const intr = intrinseque(p, g);
    return {
      valeur, intrinseque: intr.valeur, extrinseque: valeur - intr.valeur, verifAvant: verif,
      deltas, deltasIntr: intr.deltas, volInj, volSout,
      stockMoy, stockQ10, stockQ90, stockIntr: intr.stock,
      M, mDebut, F, contrat, L, y, nu, ny, politique: pol,
      /** action optimale (-1 injecter, 0 stocker, 1 soutirer) au jour m pour (indice y, stock n) */
      action(m, i, n) { return m < mDebut ? 0 : pol[(m - mDebut) * ny * NC + i * NC + n]; },
      prix,
    };
  }

  const API = { valoriser, intrinseque, courbeStylisee, preparer, ppcm, erf };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else racine.MoteurStockage = API;
})(typeof self !== "undefined" ? self : this);
