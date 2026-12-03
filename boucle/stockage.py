"""Cible « stockage_l48 » : variation hebdo du stock de gaz US Lower 48 (EIA), Bcf.

Définition de la cible :
- semaine cible = semaine qui suit la dernière semaine publiée par l'EIA (fin de semaine le vendredi) ;
- valeur réalisée = stock(semaine cible) - stock(semaine précédente), tels que publiés à la notation ;
- une prévision n'est valide que si elle est émise avant 14:00 UTC le jour de publication du rapport
  de la semaine cible (jeudi 10:30 heure de New York, soit 14:30 ou 15:30 UTC, mais mercredi ou
  vendredi les semaines de férié : voir calendrier_eia.py). Après, on refuse.

- naïf  : moyenne des variations de la même semaine sur les 5 années précédentes
          (le repère standard du marché) ;
- modèle: naïf + alpha + beta x écart moyen des 4 dernières semaines publiées à leur moyenne 5 ans
          (persistance des anomalies météo). alpha, beta par MCO sur l'historique disponible.
Quantiles des deux : résidus empiriques des semaines de la même saison (+/- 6 semaines).

Modèle v1 (météo, `prevoir(..., meteo=...)`) : le v0 + gamma_h x écart HDD + gamma_c x écart CDD de la
semaine cible à ceux des 5 mêmes semaines que le naïf (degrés-jours CPC, voir meteo.py). La semaine
cible est en grande partie écoulée à l'émission : ses premiers jours sont observés, les derniers
viennent des prévisions NOAA émises au plus tard la veille. L'apprentissage, lui, utilise la météo
observée des semaines passées (toutes publiées avant l'émission).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import QUANTILES, calendrier_eia, meteo as _meteo

CODE = "NW2_EPG0_SWO_R48_BCF"
NOM = "stockage_l48"
UNITE = "Bcf"
N_ANS = 5
N_SEMAINES_ANOMALIE = 4
DEMI_SAISON = 6  # semaines
HEURE_LIMITE_UTC = 14


def limite_emission(semaine_cible: pd.Timestamp) -> pd.Timestamp:
    """14:00 UTC le jour de publication : au moins 30 min avant (10:30 ou 12:00 à New York)."""
    jour = calendrier_eia.publication(semaine_cible).tz_localize(None).normalize()
    return (jour + pd.Timedelta(hours=HEURE_LIMITE_UTC)).tz_localize("UTC")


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


def table_meteo(table: pd.DataFrame, hebdo: pd.DataFrame) -> pd.DataFrame:
    """Ajoute à la table les écarts de degrés-jours observés à leur moyenne des 5 mêmes semaines."""
    t = table.copy()
    h = hebdo.reindex(t.index)
    m = np.array([_meteo.m5_meteo(hebdo, d) for d in t.index]).reshape(-1, 2)
    t["d_hdd"] = h["hdd"].values - m[:, 0]
    t["d_cdd"] = h["cdd"].values - m[:, 1]
    return t


def prevoir(stock: pd.Series, emise: pd.Timestamp | None = None, table: pd.DataFrame | None = None,
            meteo: tuple[pd.DataFrame, pd.DataFrame] | None = None) -> dict:
    """meteo = (info connue à l'émission via meteo.connu_a, sommes hebdo observées via meteo.hebdo_observe).
    `table` doit alors venir de table_meteo. Sans météo : modèle v0."""
    stock = stock.dropna().sort_index()
    derniere = stock.index[-1]
    cible = derniere + pd.Timedelta(days=7)
    if emise is not None:
        emise = pd.Timestamp(emise)
        emise = emise.tz_localize("UTC") if emise.tzinfo is None else emise.tz_convert("UTC")
        if emise >= limite_emission(cible):
            raise ValueError("trop tard : le rapport de la semaine cible est (presque) publié")

    if table is None:
        table = _table(stock)
        if meteo is not None:
            table = table_meteo(table, meteo[1])
    t = table.loc[:derniere]
    m5_cible = moyenne_5ans(t["delta"].reindex(t.index.union([cible])), cible)
    if np.isnan(m5_cible):
        raise ValueError("pas assez d'historique pour la moyenne 5 ans")

    # échantillon d'apprentissage : x = anomalie à t, y = écart à t+1 (tout est publié)
    x_meteo = None
    if meteo is not None:
        info, hebdo = meteo
        sem = _meteo.somme_semaine(info, cible)
        mh, mc = _meteo.m5_meteo(hebdo.loc[:derniere], cible)
        if sem is not None and not np.isnan(mh):
            x_meteo = (sem[0] - mh, sem[1] - mc, sem[2])
    cols = {"x": t["anomalie"].shift(1), "y": t["ecart"], "semaine": t["semaine"]}
    if x_meteo is not None:
        cols |= {"dh": t["d_hdd"], "dc": t["d_cdd"]}
    app = pd.DataFrame(cols).dropna()
    if len(app) < 150:
        raise ValueError("pas assez d'historique pour l'ajustement")
    X = np.column_stack([np.ones(len(app)), app["x"].values]
                        + ([app["dh"].values, app["dc"].values] if x_meteo is not None else []))
    coef, *_ = np.linalg.lstsq(X, app["y"].values, rcond=None)
    alpha, beta = float(coef[0]), float(coef[1])
    resid_mod = app["y"].values - X @ coef

    s0 = int(cible.isocalendar().week)
    m = _meme_saison(app["semaine"].values, s0)
    r_naif = app["y"].values[m]
    r_mod = resid_mod[m]

    anomalie = float(t["anomalie"].iloc[-1])
    point_mod = m5_cible + alpha + beta * anomalie
    params = {"alpha": round(alpha, 3), "beta": round(beta, 4),
              "anomalie_4s": round(anomalie, 2), "n_apprentissage": int(len(app))}
    nom_modele = "m5_anomalie_v0"
    if x_meteo is not None:
        gh, gc = float(coef[2]), float(coef[3])
        point_mod += gh * x_meteo[0] + gc * x_meteo[1]
        nom_modele = "m5_anomalie_meteo_v1"
        params |= {"gamma_hdd": round(gh, 4), "gamma_cdd": round(gc, 4),
                   "ecart_hdd": round(x_meteo[0], 1), "ecart_cdd": round(x_meteo[1], 1),
                   "jours_meteo_prevus": int(x_meteo[2])}
    q_naif = m5_cible + np.quantile(r_naif, QUANTILES) - np.median(r_naif)
    q_mod = point_mod + np.quantile(r_mod, QUANTILES) - np.median(r_mod)

    return {
        "cible": NOM,
        "unite": UNITE,
        "semaine_cible": cible.date().isoformat(),
        "limite_emission_utc": limite_emission(cible).isoformat(),
        "derniere_observation": derniere.date().isoformat(),
        "modele": {"nom": nom_modele, "quantiles": _fmt(q_mod), "parametres": params},
        "naif": {"nom": "moyenne_5_ans", "quantiles": _fmt(q_naif)},
        **({"source_meteo": _meteo.SOURCE} if x_meteo is not None else {}),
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
