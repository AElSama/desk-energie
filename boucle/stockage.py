"""Cible « stockage_l48 » : variation hebdo du stock de gaz US Lower 48 (EIA), Bcf.

Définition de la cible :
- semaine cible = semaine qui suit la dernière semaine publiée par l'EIA (fin de semaine le vendredi) ;
- valeur réalisée = stock(semaine cible) - stock(semaine précédente), tels que publiés à la notation ;
- une prévision n'est valide que si elle est émise avant le jeudi qui suit la semaine cible à
  14:00 UTC (le rapport sort à 10:30 heure de New York, soit 14:30 ou 15:30 UTC). Après, on refuse.

- naïf  : moyenne des variations de la même semaine sur les 5 années précédentes
          (le repère standard du marché) ;
- modèle: naïf + alpha + beta x écart moyen des 4 dernières semaines publiées à leur moyenne 5 ans
          (persistance des anomalies météo). alpha, beta par MCO sur l'historique disponible.
Quantiles des deux : résidus empiriques des semaines de la même saison (+/- 6 semaines).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import QUANTILES

CODE = "NW2_EPG0_SWO_R48_BCF"
NOM = "stockage_l48"
UNITE = "Bcf"
N_ANS = 5
N_SEMAINES_ANOMALIE = 4
DEMI_SAISON = 6  # semaines
HEURE_LIMITE_UTC = 14


def limite_emission(semaine_cible: pd.Timestamp) -> pd.Timestamp:
    return (pd.Timestamp(semaine_cible).normalize() + pd.Timedelta(days=6)
            + pd.Timedelta(hours=HEURE_LIMITE_UTC)).tz_localize("UTC")


def moyenne_5ans(delta: pd.Series, date: pd.Timestamp) -> float:
    vals = []
    for k in range(1, N_ANS + 1):
        cible = date - pd.DateOffset(years=k)
        i = delta.index.get_indexer([cible], method="nearest")[0]
        if i < 0 or abs((delta.index[i] - cible).days) > 3 or np.isnan(delta.iloc[i]):
            return float("nan")
        vals.append(delta.iloc[i])
    return float(np.mean(vals))


def _table(stock: pd.Series) -> pd.DataFrame:
    d = stock.diff()
    t = pd.DataFrame({"delta": d})
    t["m5"] = [moyenne_5ans(d, x) for x in d.index]
    t["ecart"] = t["delta"] - t["m5"]
    t["anomalie"] = t["ecart"].rolling(N_SEMAINES_ANOMALIE).mean()
    t["semaine"] = t.index.isocalendar().week.astype(int).values
    return t


def _meme_saison(semaines: np.ndarray, s0: int) -> np.ndarray:
    dist = np.abs(semaines - s0)
    return np.minimum(dist, 52 - dist) <= DEMI_SAISON


def prevoir(stock: pd.Series, emise: pd.Timestamp | None = None, table: pd.DataFrame | None = None) -> dict:
    stock = stock.dropna().sort_index()
    derniere = stock.index[-1]
    cible = derniere + pd.Timedelta(days=7)
    if emise is not None:
        emise = pd.Timestamp(emise)
        emise = emise.tz_localize("UTC") if emise.tzinfo is None else emise.tz_convert("UTC")
        if emise >= limite_emission(cible):
            raise ValueError("trop tard : le rapport de la semaine cible est (presque) publié")

    t = table.loc[:derniere] if table is not None else _table(stock)
    m5_cible = moyenne_5ans(t["delta"].reindex(t.index.union([cible])), cible)
    if np.isnan(m5_cible):
        raise ValueError("pas assez d'historique pour la moyenne 5 ans")

    # échantillon d'apprentissage : x = anomalie à t, y = écart à t+1 (tout est publié)
    app = pd.DataFrame({"x": t["anomalie"].shift(1), "y": t["ecart"], "semaine": t["semaine"]}).dropna()
    if len(app) < 150:
        raise ValueError("pas assez d'historique pour l'ajustement")
    X = np.column_stack([np.ones(len(app)), app["x"].values])
    coef, *_ = np.linalg.lstsq(X, app["y"].values, rcond=None)
    alpha, beta = float(coef[0]), float(coef[1])
    resid_mod = app["y"].values - X @ coef

    s0 = int(cible.isocalendar().week)
    m = _meme_saison(app["semaine"].values, s0)
    r_naif = app["y"].values[m]
    r_mod = resid_mod[m]

    anomalie = float(t["anomalie"].iloc[-1])
    point_mod = m5_cible + alpha + beta * anomalie
    q_naif = m5_cible + np.quantile(r_naif, QUANTILES) - np.median(r_naif)
    q_mod = point_mod + np.quantile(r_mod, QUANTILES) - np.median(r_mod)

    return {
        "cible": NOM,
        "unite": UNITE,
        "semaine_cible": cible.date().isoformat(),
        "limite_emission_utc": limite_emission(cible).isoformat(),
        "derniere_observation": derniere.date().isoformat(),
        "modele": {"nom": "m5_anomalie_v0", "quantiles": _fmt(q_mod),
                   "parametres": {"alpha": round(alpha, 3), "beta": round(beta, 4),
                                  "anomalie_4s": round(anomalie, 2), "n_apprentissage": int(len(app))}},
        "naif": {"nom": "moyenne_5_ans", "quantiles": _fmt(q_naif)},
    }


def realise(stock: pd.Series, prevision: dict) -> tuple[float, str] | None:
    c = pd.Timestamp(prevision["semaine_cible"])
    p = c - pd.Timedelta(days=7)
    if c not in stock.index or p not in stock.index:
        return None
    return float(stock.loc[c] - stock.loc[p]), c.date().isoformat()


def notable_apres(prevision: dict) -> pd.Timestamp:
    return pd.Timestamp(prevision["semaine_cible"]) + pd.Timedelta(days=45)


def emission_valide(emise: pd.Timestamp, prevision: dict) -> bool:
    e = pd.Timestamp(emise)
    e = e.tz_localize("UTC") if e.tzinfo is None else e.tz_convert("UTC")
    return e < pd.Timestamp(prevision["limite_emission_utc"])


def _fmt(q) -> dict[str, float]:
    return {f"{t:.2f}": round(float(v), 2) for t, v in zip(QUANTILES, q)}
