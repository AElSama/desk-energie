"""Indice « stockage_hh » : valeur d'un stockage de gaz US type, implicite dans la courbe Henry Hub
de la prévision à court terme de l'EIA (Short-Term Energy Outlook, STEO).

Pourquoi la STEO et pas les futures NYMEX : les prix du CME (et tout chiffre calculé à partir d'eux)
ne peuvent pas être republiés sans licence. La STEO est une publication de l'EIA, domaine public :
l'indice, la courbe qui le porte et tout le calcul sont publiables et vérifiables par chacun.
Conséquence à garder en tête : c'est la valeur du stockage *selon la prévision mensuelle de l'EIA*,
pas une valeur de marché.

Un point par millésime STEO (une publication par mois), méthodologie figée ci-dessous (détail et
journal des changements : indice/stockage_hh/methodologie.md) :

- installation normalisée (capacité 1), contrat de 12 mois qui démarre le 1er du mois suivant la date
  de valorisation, part vide, le gaz restant à la fin ne vaut rien (maturité constante : pas de saut
  de roulement d'une année de stockage à l'autre) ;
- courbe : NGHHUUS (spot Henry Hub, moyenne mensuelle, $/MMBtu) du millésime, constante par mois ;
- facteur d'Ornstein-Uhlenbeck calé (estimateur robuste de gas_storage) sur 3 ans de spot EIA
  quotidien strictement antérieurs à la valorisation, et courbe qui en découle :
  F(t, T) = F(0, T) exp(e^{-kappa (T - t)} Y_t - e^{-2 kappa (T - t)} v(t) / 2), martingale ;
- intrinsèque : programmation dynamique exacte sur la courbe, au pas mensuel (volumes nets par mois) ;
- total : « rolling intrinsic » (Gray et Khandelwal 2004 ; Lai, Margot et Secomandi 2010) : au début de
  chaque mois on réoptimise l'intrinsèque sur la courbe du moment et on exécute le volume du mois à son
  prix forward. Stratégie admissible, donc borne basse de la vraie valeur ; sans volatilité elle
  retrouve exactement l'intrinsèque, d'où un extrinsèque (total - intrinsèque) sans biais de méthode ;
- contrôle à chaque calcul : l'intrinsèque mensuelle doit égaler celle, au pas quotidien, du moteur
  indépendant gas_storage à 1 % près (ou à 0,005 $/MMBtu près quand elle est proche de zéro) ; sinon
  rien n'est publié.
"""
from __future__ import annotations

import io
import json
import math
import re
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

NOM = "stockage_hh"
METHODOLOGIE = "v1"
DOSSIER = Path("indice") / NOM
CSV = Path("donnees") / "derivees" / "indice_stockage_hh.csv"

# Méthodologie v1, figée le 2026-12-03. Toute modification : nouvelle version, datée dans methodologie.md.
PARAMS = {
    "inj_days": 120, "wd_days": 60,          # jours pour remplir / vider à plein débit
    "cost_in": 0.02, "cost_out": 0.02,       # $/MMBtu
    "fuel_in": 0.01,                          # part du gaz injecté consommée
    "r": 0.04,                                # taux d'actualisation annuel
    "duree_mois": 12,
    "calib_ans": 3,
    "N": 4000, "graine": 83,                  # trajectoires du rolling intrinsic, graine fixe
    "tolerance_controle": 0.01,               # |intrinsèque mensuelle / quotidienne gas_storage - 1| ...
    "tolerance_controle_abs": 0.005,          # ... ou écart absolu en $/MMBtu (intrinsèque proche de 0)
}
SERIE_STEO = "NGHHUUS"
PREMIER_MILLESIME = "2011-01"  # avant 2011, la STEO donne le Henry Hub en $/Mcf (NGHHMCF)
URL_COURANT = "https://www.eia.gov/outlooks/steo/xls/STEO_m.xlsx"
URL_ARCHIVE = "https://www.eia.gov/outlooks/steo/archives/{mois}{aa:02d}_base.{ext}"
MOIS_EN = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MOIS_URL = [m.lower() for m in MOIS_EN]
USER_AGENT = "desk-energie-boucle/1.0"

COLONNES = [
    "millesime_steo", "date_prevision_steo", "date_valorisation", "cycle_debut", "cycle_fin",
    "intrinseque_usd_mmbtu", "extrinseque_usd_mmbtu", "total_usd_mmbtu", "ic95_usd_mmbtu",
    "part_extrinseque", "kappa_par_an", "sigma_par_an", "controle_intrinseque_ecart_rel",
    "methodologie", "mode", "calcule_le_utc",
]

# ---------------------------------------------------------------------------
# Lecture d'un fichier STEO (xls ou xlsx, toutes les mises en page depuis 2011)
# ---------------------------------------------------------------------------
def lire_steo(contenu: bytes) -> dict:
    """Renvoie {"millesime": "AAAA-MM", "date_prevision": date | None, "courbe": Series mensuelle}."""
    xl = pd.ExcelFile(io.BytesIO(contenu))
    for feuille in xl.sheet_names:
        df = xl.parse(feuille, header=None)
        if df.shape[1] < 3:
            continue
        col0 = df.iloc[:, 0].astype(str).str.strip()
        lignes = df.index[col0 == SERIE_STEO]
        if len(lignes) == 0:
            continue
        hm = next(i for i in range(min(12, len(df)))
                  if (df.iloc[i].astype(str).str.strip() == "Jan").sum() >= 3)
        dates, vals, annee = [], [], None
        for j in range(2, df.shape[1]):
            a = pd.to_numeric(df.iat[hm - 1, j], errors="coerce")
            if pd.notna(a):
                annee = int(a)
            m = str(df.iat[hm, j]).strip()
            v = pd.to_numeric(df.iat[lignes[0], j], errors="coerce")
            if annee and m in MOIS_EN and pd.notna(v):
                dates.append(pd.Timestamp(annee, MOIS_EN.index(m) + 1, 1))
                vals.append(float(v))
        entete = " ".join(str(v) for v in df.iloc[:6, :3].values.ravel())
        mm = re.search(r"Outlook\s*[-–]\s*([A-Z][a-z]+)\s+(\d{4})", entete)
        if not mm:
            raise ValueError("millésime STEO introuvable dans l'en-tête")
        mois = ["January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December"].index(mm.group(1)) + 1
        dp = re.search(r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})", entete.split("Outlook")[0] + " "
                       + " ".join(str(v) for v in df.iloc[:6, 0].values))
        date_prev = None
        if dp:
            try:
                date_prev = datetime.strptime(" ".join(dp.groups()), "%B %d %Y").date()
            except ValueError:
                date_prev = None
        return {"millesime": f"{mm.group(2)}-{mois:02d}", "date_prevision": date_prev,
                "courbe": pd.Series(vals, index=pd.DatetimeIndex(dates), name=SERIE_STEO)}
    raise ValueError(f"série {SERIE_STEO} absente du fichier STEO")


def date_valorisation(millesime: str, date_prevision: date | None) -> date:
    """La date de prévision imprimée dans le fichier (depuis 2024) ; sinon le premier jeudi du mois,
    date habituelle de clôture de la prévision."""
    if date_prevision:
        return date_prevision
    d = date.fromisoformat(millesime + "-01")
    return d + timedelta(days=(3 - d.weekday()) % 7)


def _mois_plus(d: date, k: int) -> date:
    a, m = divmod(d.month - 1 + k, 12)
    return date(d.year + a, m + 1, 1)


def cycle(valo: date) -> tuple[date, date]:
    debut = _mois_plus(date(valo.year, valo.month, 1), 1)
    return debut, _mois_plus(debut, PARAMS["duree_mois"])


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------
def _facility():
    from gas_storage import market as MK
    return MK.Facility(inj_days=PARAMS["inj_days"], wd_days=PARAMS["wd_days"], cost_in=PARAMS["cost_in"],
                       cost_out=PARAMS["cost_out"], fuel_in=PARAMS["fuel_in"])


def prix_du_cycle(courbe: pd.Series, valo: date) -> tuple[list[date], np.ndarray]:
    """Les 12 mois du cycle et leur prix STEO."""
    debut, _ = cycle(valo)
    mois = [_mois_plus(debut, k) for k in range(PARAMS["duree_mois"])]
    manque = [m for m in mois if pd.Timestamp(m) not in courbe.index]
    if manque:
        raise ValueError(f"courbe STEO incomplète pour le cycle : {manque[0]} manquant")
    return mois, np.array([float(courbe[pd.Timestamp(m)]) for m in mois])


def calibrer(spot: pd.Series, valo: date) -> tuple[float, float]:
    from gas_storage import market as MK
    s = spot[spot.index < pd.Timestamp(valo)].dropna()
    s = s[s > 0]
    w = s[s.index >= pd.Timestamp(valo) - pd.DateOffset(years=PARAMS["calib_ans"])]
    if len(w) < 250 * PARAMS["calib_ans"] - 60:
        raise ValueError("historique spot insuffisant pour le calage")
    kappa, sigma, _ = MK.calibrate_ou(w.values)
    return float(kappa), float(sigma)


def _grille():
    """Stock sur une grille de pas 1/L, L = ppcm des durées : un jour de débit = un nombre entier de pas."""
    L = math.lcm(PARAMS["inj_days"], PARAMS["wd_days"])
    return L, L // PARAMS["inj_days"], L // PARAMS["wd_days"]


def dp_mensuelle(F: np.ndarray, jours: np.ndarray, actu: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Programmation dynamique au pas mensuel, vectorisée sur les trajectoires.

    F : (N, K) prix des K mois restants ; jours : (K,) jours de chaque mois ; actu : (K,) facteurs
    d'actualisation des flux de chaque mois. Volume net par mois, au plus jours x débit.
    Renvoie V0 (N, L + 1), valeur en fonction du stock de départ, et a0 (N, L + 1), le nombre de pas
    de stock (signé) à exécuter dans le premier mois."""
    p = PARAMS
    L, pin, pout = _grille()
    N, K = F.shape
    V = np.zeros((N, L + 1))
    a0 = np.zeros((N, L + 1), dtype=int)
    for k in range(K - 1, -1, -1):
        cout_in = (F[:, k] * (1 + p["fuel_in"]) + p["cost_in"])[:, None] / L * actu[k]
        gain_out = (F[:, k] - p["cost_out"])[:, None] / L * actu[k]
        best = V.copy()
        arg = np.zeros((N, L + 1), dtype=int)
        for s in range(1, int(jours[k]) * pin + 1):           # injecter s pas
            cand = np.full((N, L + 1), -np.inf)
            cand[:, : L + 1 - s] = V[:, s:] - s * cout_in
            m = cand > best
            best[m], arg[m] = cand[m], s
        for s in range(1, int(jours[k]) * pout + 1):          # soutirer s pas
            cand = np.full((N, L + 1), -np.inf)
            cand[:, s:] = V[:, : L + 1 - s] + s * gain_out
            m = cand > best
            best[m], arg[m] = cand[m], -s
        V = best
        if k == 0:
            a0 = arg
    return V, a0


def _calendrier(valo: date, mois: list[date]):
    t = np.array([(m - valo).days for m in mois], float)                  # début de chaque mois, en jours
    jours = np.array([(_mois_plus(m, 1) - m).days for m in mois])
    actu = np.exp(-PARAMS["r"] * (t + jours / 2) / 365.0)                  # flux au milieu du mois
    return t, jours, actu


def intrinseque(valo: date, mois: list[date], prix: np.ndarray) -> float:
    _, jours, actu = _calendrier(valo, mois)
    V, _ = dp_mensuelle(prix[None, :], jours, actu)
    return float(V[0, 0])


def intrinseque_quotidienne(valo: date, mois: list[date], prix: np.ndarray) -> float:
    """Contrôle indépendant : DP exacte au pas quotidien du moteur gas_storage, même courbe."""
    from gas_storage import market as MK
    debut, fin = cycle(valo)
    curve = MK.ForwardCurve(as_of=valo, months=[date(valo.year, valo.month, 1)] + mois,
                            prices=np.concatenate([[prix[0]], prix]))
    phys = MK.make_market_storage(curve, _facility(), valo, debut, fin, 1.0, 1e-3, r=PARAMS["r"])
    return float(MK.intrinsic_value(phys, _facility(), return_schedule=False))


def rolling_intrinsic(valo: date, mois: list[date], prix: np.ndarray, kappa: float, sigma: float,
                      N: int | None = None, graine: int | None = None) -> tuple[float, float]:
    """Moyenne et demi-largeur de l'IC 95 % de la valeur actualisée du rolling intrinsic."""
    N = N or PARAMS["N"]
    rng = np.random.default_rng(PARAMS["graine"] if graine is None else graine)
    t, jours, actu = _calendrier(valo, mois)
    K = len(mois)
    L, _, _ = _grille()
    # jours de livraison de chaque mois, en jours depuis la valorisation
    jours_liv = [np.arange(t[k], t[k] + jours[k]) for k in range(K)]
    # Y aux dates de décision, transitions exactes de l'OU
    Y = np.zeros(N)
    t_prec = 0.0
    stock = np.zeros(N, dtype=int)
    pv = np.zeros(N)

    def var(dt):
        return sigma ** 2 / (2 * kappa) * (1 - np.exp(-2 * kappa * dt / 365.0))

    for k in range(K):
        dt = t[k] - t_prec
        Y = Y * math.exp(-kappa * dt / 365.0) + math.sqrt(var(dt)) * rng.standard_normal(N)
        t_prec = t[k]
        v_t = var(t[k])
        # courbe vue en t_k : moyenne mensuelle de E_t[S_T]
        Fk = np.empty((N, K - k))
        for j in range(k, K):
            a = np.exp(-kappa * (jours_liv[j] - t[k]) / 365.0)                   # (n_jours,)
            Fk[:, j - k] = prix[j] * np.exp(np.outer(Y, a) - 0.5 * v_t * a ** 2).mean(axis=1)
        _, a0 = dp_mensuelle(Fk, jours[k:], actu[k:] / actu[k])
        s = a0[np.arange(N), stock]
        f = Fk[:, 0]
        p = PARAMS
        cf = np.where(s > 0, -s / L * (f * (1 + p["fuel_in"]) + p["cost_in"]), -s / L * (f - p["cost_out"]))
        pv += actu[k] * cf
        stock = stock + s
    return float(pv.mean()), float(1.96 * pv.std(ddof=1) / math.sqrt(N))


def calculer(steo: dict, spot: pd.Series, mode: str = "courant",
             maintenant: datetime | None = None) -> dict:
    valo = date_valorisation(steo["millesime"], steo["date_prevision"])
    mois, prix = prix_du_cycle(steo["courbe"], valo)
    kappa, sigma = calibrer(spot, valo)
    intr = intrinseque(valo, mois, prix)
    ref = intrinseque_quotidienne(valo, mois, prix)
    ecart = intr / ref - 1 if ref > 1e-9 else intr - ref
    if abs(ecart) > PARAMS["tolerance_controle"] and abs(intr - ref) > PARAMS["tolerance_controle_abs"]:
        raise RuntimeError(f"{steo['millesime']} : contrôle de l'intrinsèque en échec ({ecart:+.2%}), rien publié")
    tot, ic = rolling_intrinsic(valo, mois, prix, kappa, sigma)
    extr = tot - intr
    debut, fin = cycle(valo)
    maintenant = maintenant or datetime.now(timezone.utc)
    return {
        "indice": NOM,
        "methodologie": METHODOLOGIE,
        "mode": mode,
        "millesime_steo": steo["millesime"],
        "date_prevision_steo": steo["date_prevision"].isoformat() if steo["date_prevision"] else None,
        "date_valorisation": valo.isoformat(),
        "cycle_debut": debut.isoformat(),
        "cycle_fin": fin.isoformat(),
        "intrinseque_usd_mmbtu": round(intr, 4),
        "extrinseque_usd_mmbtu": round(extr, 4),
        "total_usd_mmbtu": round(tot, 4),
        "ic95_usd_mmbtu": round(ic, 4),
        "part_extrinseque": round(extr / tot, 4) if tot > 1e-9 else None,
        "kappa_par_an": round(kappa, 4),
        "sigma_par_an": round(sigma, 4),
        "controle_intrinseque_ecart_rel": round(ecart, 5),
        "calcule_le_utc": maintenant.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {
            "courbe": f"U.S. EIA, Short-Term Energy Outlook, {steo['millesime']}, série {SERIE_STEO} (domaine public)",
            "spot": "U.S. EIA, Henry Hub spot quotidien RNGWHHD (domaine public)",
            "moteur": "boucle/indice_stockage.py ; calage et contrôle : gas_storage "
                      "(github.com/AElSama/gas-storage-optimal-switching)",
        },
    }


# ---------------------------------------------------------------------------
# Publication : un fichier par millésime, en ajout seul, puis CSV régénéré
# ---------------------------------------------------------------------------
def chemin(racine: Path, millesime: str) -> Path:
    return Path(racine) / DOSSIER / f"{millesime}.json"


def ecrire(racine: Path, rec: dict) -> Path | None:
    f = chemin(racine, rec["millesime_steo"])
    if f.exists():
        return None  # jamais réécrit
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f


def lire_tous(racine: Path) -> list[dict]:
    d = Path(racine) / DOSSIER
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(d.glob("*.json"))] if d.exists() else []


def regenerer_csv(racine: Path) -> Path:
    recs = sorted(lire_tous(racine), key=lambda r: r["millesime_steo"])
    f = Path(racine) / CSV
    f.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame([{c: r.get(c) for c in COLONNES} for r in recs], columns=COLONNES)
    df.to_csv(f, index=False, lineterminator="\n")
    return f


def _get(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except Exception:  # noqa: BLE001
        return None


def telecharger_millesime(millesime: str, cache: Path) -> bytes | None:
    a, m = int(millesime[:4]), int(millesime[5:])
    cache = Path(cache) / "steo"
    cache.mkdir(parents=True, exist_ok=True)
    for ext in ("xlsx", "xls"):
        f = cache / f"{millesime}.{ext}"
        if f.exists():
            return f.read_bytes()
        b = _get(URL_ARCHIVE.format(mois=MOIS_URL[m - 1], aa=a % 100, ext=ext))
        if b and b[:2] in (b"PK", b"\xd0\xcf"):
            f.write_bytes(b)
            return b
    return None


def spot_eia(cache: Path) -> pd.Series:
    from . import eia
    return eia.telecharger("RNGWHHD", cache)


def mettre_a_jour(racine: Path, cache: Path, maintenant: datetime | None = None) -> list[Path]:
    """Publie le millésime STEO courant s'il n'est pas déjà publié. Appelé chaque jour ouvré :
    ne fait rien tant que l'EIA n'a pas sorti de nouveau millésime."""
    b = _get(URL_COURANT)
    if not b:
        raise RuntimeError("STEO courante injoignable")
    steo = lire_steo(b)
    if chemin(racine, steo["millesime"]).exists():
        print(f"indice : millésime STEO {steo['millesime']} déjà publié")
        return []
    f = ecrire(racine, calculer(steo, spot_eia(cache), "courant", maintenant))
    return [f] if f else []


def reconstituer(racine: Path, cache: Path, debut: str = PREMIER_MILLESIME, fin: str | None = None,
                 maintenant: datetime | None = None) -> list[Path]:
    """Historique à partir des millésimes STEO archivés par l'EIA. Chaque point n'utilise que la courbe
    du millésime et le spot antérieur à sa date de valorisation ; mode = « reconstitue » (calculé
    après coup, donc sans preuve d'antériorité, contrairement aux points « courant »)."""
    spot = spot_eia(cache)
    out = []
    m = date.fromisoformat(debut + "-01")
    stop = date.fromisoformat((fin or date.today().strftime("%Y-%m")) + "-01")
    while m <= stop:
        mil = m.strftime("%Y-%m")
        if not chemin(racine, mil).exists():
            b = telecharger_millesime(mil, cache)
            if b is None:
                print(f"indice : millésime {mil} introuvable dans les archives EIA")
            else:
                steo = lire_steo(b)
                if steo["millesime"] != mil:
                    print(f"indice : {mil} annoncé, fichier {steo['millesime']} : ignoré")
                else:
                    try:
                        f = ecrire(racine, calculer(steo, spot, "reconstitue", maintenant))
                    except (RuntimeError, ValueError) as e:
                        print(f"indice : {mil} non publié ({e})")
                    else:
                        print(f"indice : {f.relative_to(racine)}", flush=True)
                        out.append(f)
        m = _mois_plus(m, 1)
    return out
