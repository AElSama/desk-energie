/* Interface de la démo : lit les réglages, appelle MoteurStockage.valoriser, dessine les graphiques. */
(function () {
  "use strict";
  const ME = window.MoteurStockage;
  const $ = (id) => document.getElementById(id);
  const DATE_VAL = "2026-12-01", DEBUT = "2027-04-01", FIN = "2028-04-01", NIVEAU = 3.0, N_MOIS = 16;
  const MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  const nomMois = (cle) => MOIS[+cle.slice(5, 7) - 1] + " " + cle.slice(2, 4);
  const fr = (x, d) => x.toLocaleString("fr-FR", { minimumFractionDigits: d, maximumFractionDigits: d });
  const NS = "http://www.w3.org/2000/svg";
  const bulle = $("bulle");
  let res = null, courbe = null, capa = 10;

  function el(nom, attrs, parent) {
    const e = document.createElementNS(NS, nom);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function texte(parent, x, y, t, ancre, cls) {
    const e = el("text", { x, y, "text-anchor": ancre || "middle", class: cls || "axe" }, parent);
    e.textContent = t; return e;
  }
  function montrer(ev, html) {
    bulle.innerHTML = html; bulle.style.display = "block";
    const w = bulle.offsetWidth, x = ev.clientX + 14;
    bulle.style.left = (x + w > window.innerWidth - 8 ? ev.clientX - w - 14 : x) + "px";
    bulle.style.top = (ev.clientY + 14) + "px";
  }
  const cacher = () => { bulle.style.display = "none"; };
  function graduations(min, max, n) {
    const pas0 = (max - min) / n, p = Math.pow(10, Math.floor(Math.log10(pas0)));
    const pas = [1, 2, 2.5, 5, 10].map((k) => k * p).find((k) => k >= pas0);
    const out = []; for (let v = Math.ceil(min / pas) * pas; v <= max + 1e-9; v += pas) out.push(+v.toFixed(10));
    return out;
  }
  const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

  function params() {
    const sigma = +$("sigma").value, kappa = Math.exp(+$("kappa").value);
    capa = +$("capa").value;
    courbe = ME.courbeStylisee(DATE_VAL, N_MOIS, NIVEAU, +$("ecart").value);
    $("v-sigma").textContent = fr(sigma * 100, 0) + " %";
    $("v-kappa").textContent = fr(kappa, 1) + " /an";
    $("demivie").textContent = "demi-vie d'un choc : " + fr(Math.log(2) / kappa * 365, 0) + " jours ; 13 /an = calage EIA";
    $("v-ecart").textContent = fr(+$("ecart").value, 2) + " $/MMBtu";
    $("v-capa").textContent = fr(capa, 0) + " M MMBtu";
    return { dateVal: DATE_VAL, debut: DEBUT, fin: FIN, courbe, sigma, kappa,
             joursInj: +$("inj").value, joursSout: +$("sout").value,
             coutInj: 0.02, coutSout: 0.02, fuel: 0.01, r: 0.04, C0: 0 };
  }

  // ---- tuiles
  function tuiles() {
    const m = (v) => fr(v * capa, 2) + " M$";
    $("t-intr").textContent = fr(res.intrinseque, 3) + " $"; $("t-intr2").textContent = "par MMBtu · " + m(res.intrinseque);
    $("t-ext").textContent = fr(res.extrinseque, 3) + " $";
    $("t-ext2").textContent = "par MMBtu · " + m(res.extrinseque) + " · " +
      (res.valeur > 0 ? fr(100 * res.extrinseque / res.valeur, 0) : "0") + " % du total";
    $("t-tot").textContent = fr(res.valeur, 3) + " $"; $("t-tot2").textContent = "par MMBtu · " + m(res.valeur);
  }

  // ---- courbe
  function gCourbe() {
    const W = 460, H = 220, g = { l: 40, r: 16, t: 10, b: 28 };
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Courbe à terme stylisée" });
    const ymax = Math.max(4.6, ...courbe.map((c) => c.prix)), ymin = 0;
    const bw = (W - g.l - g.r) / courbe.length, Y = (v) => g.t + (H - g.t - g.b) * (1 - (v - ymin) / (ymax - ymin));
    const iD = courbe.findIndex((c) => c.mois === DEBUT.slice(0, 7));
    el("rect", { x: g.l + iD * bw, y: g.t, width: 12 * bw, height: H - g.t - g.b, fill: "var(--grille)", opacity: .5 }, svg);
    for (const v of graduations(ymin, ymax, 4)) {
      el("line", { x1: g.l, x2: W - g.r, y1: Y(v), y2: Y(v), class: "gr" }, svg);
      texte(svg, g.l - 6, Y(v) + 4, fr(v, 1), "end");
    }
    courbe.forEach((c, k) => {
      const x = g.l + k * bw + 2, h = Y(0) - Y(c.prix);
      const r = el("rect", { x, y: Y(c.prix), width: bw - 4, height: h, rx: 3, fill: "var(--base)" }, svg);
      r.addEventListener("mousemove", (ev) => montrer(ev, `<b>${nomMois(c.mois)}</b><br>${fr(c.prix, 2)} $/MMBtu`));
      r.addEventListener("mouseleave", cacher);
      if (k % 3 === 0) texte(svg, x + bw / 2 - 2, H - 8, nomMois(c.mois));
    });
    $("g-courbe").replaceChildren(svg);
  }

  // ---- stock
  function gStock() {
    const W = 460, H = 220, g = { l: 40, r: 16, t: 10, b: 28 }, M = res.M;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Niveau du stock" });
    const X = (m) => g.l + (W - g.l - g.r) * m / M, Y = (v) => g.t + (H - g.t - g.b) * (1 - v);
    for (const v of [0, .25, .5, .75, 1]) {
      el("line", { x1: g.l, x2: W - g.r, y1: Y(v), y2: Y(v), class: v === 0 ? "zero" : "gr" }, svg);
      texte(svg, g.l - 6, Y(v) + 4, fr(v * 100, 0) + " %", "end");
    }
    courbe.forEach((c, k) => {
      if (k % 3) return;
      const m = Math.round((Date.UTC(+c.mois.slice(0, 4), +c.mois.slice(5, 7) - 1, 1) - Date.UTC(2026, 11, 1)) / 864e5);
      texte(svg, X(m), H - 8, nomMois(c.mois));
    });
    const pts = (a, step) => Array.from({ length: M + 1 }, (_, m) => m).filter((m) => m % step === 0 || m === M)
      .map((m) => `${X(m).toFixed(1)},${Y(a[m]).toFixed(1)}`);
    const haut = pts(res.stockQ90, 2), bas = pts(res.stockQ10, 2).reverse();
    el("polygon", { points: haut.concat(bas).join(" "), fill: "var(--s1)", opacity: .22 }, svg);
    el("polyline", { points: pts(res.stockMoy, 2).join(" "), fill: "none", stroke: "var(--s1)", "stroke-width": 2 }, svg);
    el("polyline", { points: pts(res.stockIntr, 1).join(" "), fill: "none", stroke: "var(--ink)", "stroke-width": 2, "stroke-dasharray": "5 3" }, svg);
    const curseur = el("line", { y1: g.t, y2: H - g.b, stroke: "var(--base)", visibility: "hidden" }, svg);
    const zone = el("rect", { x: g.l, y: g.t, width: W - g.l - g.r, height: H - g.t - g.b, fill: "transparent" }, svg);
    zone.addEventListener("mousemove", (ev) => {
      const b = svg.getBoundingClientRect(), xs = (ev.clientX - b.left) * W / b.width;
      const m = Math.max(0, Math.min(M, Math.round((xs - g.l) / (W - g.l - g.r) * M)));
      curseur.setAttribute("x1", X(m)); curseur.setAttribute("x2", X(m)); curseur.setAttribute("visibility", "visible");
      const d = new Date(Date.UTC(2026, 11, 1) + m * 864e5).toISOString().slice(0, 10);
      montrer(ev, `<b>${d}</b><br>Plan intrinsèque : ${fr(res.stockIntr[m] * 100, 0)} %<br>Espérance : ${fr(res.stockMoy[m] * 100, 0)} %` +
        `<br>10 %–90 % : ${fr(res.stockQ10[m] * 100, 0)}–${fr(res.stockQ90[m] * 100, 0)} %`);
    });
    zone.addEventListener("mouseleave", () => { cacher(); curseur.setAttribute("visibility", "hidden"); });
    $("g-stock").replaceChildren(svg);
  }

  // ---- deltas
  function gDeltas() {
    const W = innerWidth < 600 ? 480 : 940, H = 240, g = { l: 56, r: 8, t: 12, b: 28 };
    const k0 = courbe.findIndex((c) => c.mois === DEBUT.slice(0, 7)), ks = Array.from({ length: 12 }, (_, i) => k0 + i);
    const vals = ks.flatMap((k) => [res.deltas[k], res.deltasIntr[k]]).map((v) => v * capa);
    const lim = Math.max(0.5, ...vals.map(Math.abs)) * 1.08;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Deltas par contrat mensuel" });
    const Y = (v) => g.t + (H - g.t - g.b) * (1 - (v + lim) / (2 * lim)), bw = (W - g.l - g.r) / 12;
    for (const v of graduations(-lim, lim, 6)) {
      el("line", { x1: g.l, x2: W - g.r, y1: Y(v), y2: Y(v), class: v === 0 ? "zero" : "gr" }, svg);
      texte(svg, g.l - 6, Y(v) + 4, fr(v, Math.abs(v) < 1 && v !== 0 ? 1 : 0) + " M", "end");
    }
    ks.forEach((k, i) => {
      const x = g.l + i * bw;
      [[res.deltasIntr[k], "var(--ink2)", 0], [res.deltas[k], "var(--s1)", 1]].forEach(([v, c, j]) => {
        v *= capa;
        const y0 = Y(0), y1 = Y(v), w = (bw - 14) / 2;
        const r = el("rect", { x: x + 5 + j * (w + 2), y: Math.min(y0, y1), width: w, height: Math.max(1, Math.abs(y1 - y0)), rx: 3, fill: c }, svg);
        r.addEventListener("mousemove", (ev) => montrer(ev, `<b>${nomMois(courbe[k].mois)}</b><br>Delta intrinsèque : ${fr(res.deltasIntr[k] * capa, 2)} M MMBtu` +
          `<br>Delta total : ${fr(res.deltas[k] * capa, 2)} M MMBtu`));
        r.addEventListener("mouseleave", cacher);
      });
      if (W > 600 || i % 2 === 0) texte(svg, x + bw / 2, H - 8, nomMois(courbe[k].mois));
    });
    $("g-deltas").replaceChildren(svg);
    let t = "<table><tr><th>Mois</th><th>Delta intrinsèque (M MMBtu)</th><th>Delta total (M MMBtu)</th><th>Injecté espéré</th><th>Soutiré espéré</th></tr>";
    for (const k of ks) t += `<tr><td>${nomMois(courbe[k].mois)}</td><td>${fr(res.deltasIntr[k] * capa, 2)}</td><td>${fr(res.deltas[k] * capa, 2)}</td>` +
      `<td>${fr(res.volInj[k] * 100, 0)} %</td><td>${fr(res.volSout[k] * 100, 0)} %</td></tr>`;
    $("t-deltas").innerHTML = t + "</table><p class=\"discret\" style=\"font-size:.8rem\">Volumes en % de la capacité utile.</p>";
  }

  // ---- carte de décision
  function carte() {
    const j = +$("jour").value, m = res.mDebut + j, cv = $("carte");
    const d = new Date(Date.UTC(2026, 11, 1) + m * 864e5).toISOString().slice(0, 10);
    $("titre-carte").textContent = d;
    const NX = 120, NYp = 64, L = res.L;
    // fenêtre de prix : +-3 écarts-types stationnaires du facteur (la grille couvre +-5)
    const sd = -res.y[0] / 5, lo = res.F[m] * Math.exp(-3 * sd), hi = res.F[m] * Math.exp(3 * sd);
    cv.width = NX; cv.height = NYp;
    const ctx = cv.getContext("2d"), img = ctx.createImageData(NX, NYp);
    const hex = (h) => { const c = h.replace("#", ""); return [0, 2, 4].map((i) => parseInt(c.slice(i, i + 2), 16)); };
    const coul = { "-1": hex(css("--s1")), "0": hex(css("--neutre")), "1": hex(css("--s2")) };
    const yIdx = (S) => { // indice du treillis le plus proche du prix S
      const yv = Math.log(S / res.F[m]) + res.nu[m], h = res.y[1] - res.y[0];
      return Math.max(0, Math.min(res.ny - 1, Math.round((yv - res.y[0]) / h)));
    };
    for (let r = 0; r < NYp; r++) {
      const S = lo + (hi - lo) * (1 - (r + 0.5) / NYp), i = yIdx(S);
      for (let c = 0; c < NX; c++) {
        const n = Math.round((c + 0.5) / NX * L), a = res.action(m, i, n), [R, G, B] = coul[a], o = (r * NX + c) * 4;
        img.data[o] = R; img.data[o + 1] = G; img.data[o + 2] = B; img.data[o + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    const yF = Math.round((1 - (res.F[m] - lo) / (hi - lo)) * NYp);
    ctx.fillStyle = css("--ink"); ctx.fillRect(0, yF, NX, 1);
    cv.style.height = "260px";
    const ax = $("axe-prix"); ax.innerHTML = "";
    for (const v of graduations(lo, hi, 4)) {
      const s = document.createElement("span");
      s.style.cssText = `position:absolute;right:4px;top:calc(${(1 - (v - lo) / (hi - lo)) * 100}% - 8px)`;
      s.textContent = fr(v, 1) + " $"; ax.appendChild(s);
    }
    cv.onmousemove = (ev) => {
      const b = cv.getBoundingClientRect(), fx = (ev.clientX - b.left) / b.width, fy = (ev.clientY - b.top) / b.height;
      const S = lo + (hi - lo) * (1 - fy), n = Math.round(fx * L), a = res.action(m, yIdx(S), n);
      montrer(ev, `Spot ${fr(S, 2)} $/MMBtu (forward ${fr(res.F[m], 2)})<br>Stock ${fr(n / L * 100, 0)} %<br><b>${{ "-1": "Injecter", "0": "Stocker", "1": "Soutirer" }[a]}</b>`);
    };
    cv.onmouseleave = cacher;
  }

  let minuteur = null, enCours = false, encore = false;
  function calculer() {
    if (enCours) { encore = true; return; }
    enCours = true; $("etat").textContent = "Calcul…";
    setTimeout(() => {
      const p = params(), t = performance.now();
      try {
        res = ME.valoriser(p);
        tuiles(); gCourbe(); gStock(); gDeltas(); carte();
        $("etat").textContent = `Calculé en ${fr((performance.now() - t) / 1000, 1)} s sur un treillis de ${res.ny} prix × ${res.L + 1} niveaux de stock × ${res.M} jours.`;
      } catch (e) { $("etat").textContent = "Erreur : " + e.message; }
      enCours = false;
      if (encore) { encore = false; calculer(); }
    }, 20);
  }
  const plusTard = () => { params(); clearTimeout(minuteur); minuteur = setTimeout(calculer, 250); };
  for (const id of ["sigma", "kappa", "ecart", "inj", "sout"]) { $(id).addEventListener("input", plusTard); $(id).addEventListener("change", plusTard); }
  $("capa").addEventListener("input", () => { params(); if (res) { tuiles(); gDeltas(); } });
  $("jour").addEventListener("input", () => { if (res) carte(); });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => { if (res) carte(); });
  calculer();
})();
