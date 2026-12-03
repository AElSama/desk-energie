"""Challenger v2 du stockage_l48, publié en parallèle du modèle v1 (période d'essai), sans le remplacer.

Même cible, même naïf, mêmes sources que le v1 (stock EIA, degrés-jours NOAA CPC), même règle d'information
à l'émission (meteo.connu_a). Trois changements, testés un par un dans le labo (walk-forward 2017-2026) :

1. Biais qui persiste : on remplace l'anomalie brute des 4 dernières semaines par le résidu du modèle météo
   des semaines passées (dernière semaine, et moyenne des 3 d'avant). Ce résidu, c'est ce que la météo
   n'explique pas : production, GNL, nucléaire, flux... qui changent lentement.
2. Réponse à la météo qui dépend de la saison : un degré-jour d'écart ne pèse pas pareil en novembre et
   en janvier. Écart HDD et CDD multipliés par leur niveau normal (et le carré pour les HDD).
3. Météo par région : écarts HDD des quatre grands groupes de divisions (voir meteo_regions.py). Le froid
   au Texas, par exemple, coupe aussi la production (freeze-offs).

Écart à la moyenne 5 ans (y) = a + b1 résidu(L) + b2 moyenne des résidus(L-3..L-1) + météo.
Résidus obtenus par une première régression y ~ météo sur les mêmes semaines (toutes publiées à l'émission).
Intervalles (v2b) : l'erreur double quand le sud (Texas, Louisiane) est anormalement froid, à cause du gel
des puits. On prédit donc la taille de l'erreur : |résidu hors échantillon (leave-one-out)| ~ niveau normal de
chauffage + froid anormal au sud. Les résidus divisés par cette taille donnent la forme des quantiles, qu'on
remet à l'échelle de la semaine cible. La semaine est signalée « à risque » au-delà de SEUIL_FROID_SUD.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import meteo as _meteo
from . import meteo_regions as _reg
from . import stockage as _s

NOM_MODELE = "m5_meteo_regions_biais_v2b"
SEUIL_FROID_SUD = 50.0  # degrés-jours de la semaine au-dessus de la normale, South Central : semaine à risque
ECHELLE_MIN = 2.0
GROUPES = tuple(_reg.GROUPES)
COLS_METEO = ("dh", "dc", "dh_x", "dc_x", "dh_x2") + tuple(f"dh_{g}" for g in GROUPES)
N_MIN = 150


def hebdo(daily: pd.DataFrame, cols) -> pd.DataFrame:
    """Sommes samedi -> vendredi, semaines complètes seulement."""
    w = daily[list(cols)].resample("W-FRI")
    s, n = w.sum(), w.count()
    return s[(n == 7).all(axis=1)]


def normale_5ans(hw: pd.DataFrame, dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Moyenne des 5 mêmes semaines des années passées (appariement de stockage.moyenne_5ans)."""
    vals = []
    for k in range(1, 6):
        c = dates - pd.DateOffset(years=k)
        i = hw.index.get_indexer(c, method="nearest")
        ok = (i >= 0) & (np.abs((hw.index[np.maximum(i, 0)] - c).days) <= 3)
        v = hw.to_numpy()[np.maximum(i, 0)].astype(float)
        v[~ok] = np.nan
        vals.append(v)
    return pd.DataFrame(np.mean(vals, axis=0), index=dates, columns=hw.columns)


def _features(sem: pd.DataFrame, norm: pd.DataFrame) -> pd.DataFrame:
    """sem : sommes hebdo hdd, cdd, hdd_E... ; norm : leurs normales. Mêmes index."""
    f = pd.DataFrame(index=sem.index)
    hn, cn = norm["hdd"], norm["cdd"]
    f["dh"], f["dc"] = sem["hdd"] - hn, sem["cdd"] - cn
    f["dh_x"], f["dc_x"] = f["dh"] * hn / 100, f["dc"] * cn / 100
    f["dh_x2"] = f["dh"] * (hn / 100) ** 2
    for g in GROUPES:
        f[f"dh_{g}"] = sem[f"hdd_{g}"] - norm[f"hdd_{g}"]
    return f


def _mco(X: np.ndarray, y: np.ndarray) -> np.ndarray:
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return coef


def prevoir(stock: pd.Series, emise: pd.Timestamp, info: pd.DataFrame, obs: pd.DataFrame,
            info_reg: pd.DataFrame, obs_reg: pd.DataFrame, table: pd.DataFrame | None = None) -> dict:
    """Bloc « challenger » d'une prévision de stockage.

    info / info_reg : météo connue à l'émission jour par jour (meteo.connu_a sur les tableaux CONUS et régions).
    obs / obs_reg   : observations quotidiennes (seules les dates <= E-3 sont utilisées).
    table           : stockage._table(stock) déjà calculée (backtest), sinon recalculée.
    """
    stock = stock.dropna().sort_index()
    derniere = stock.index[-1]
    cible = derniere + pd.Timedelta(days=7)
    e = pd.Timestamp(emise)
    e = e.tz_localize("UTC") if e.tzinfo is None else e.tz_convert("UTC")
    lim = e.tz_localize(None).normalize() - pd.Timedelta(days=_meteo.RETARD_OBS_JOURS)

    t = (_s._table(stock) if table is None else table).loc[:derniere]
    m5_cible = _s.moyenne_5ans(t["delta"].reindex(t.index.union([cible])), cible)
    if np.isnan(m5_cible):
        raise ValueError("pas assez d'historique pour la moyenne 5 ans")

    quot = pd.concat([obs[["hdd", "cdd"]], obs_reg[[f"hdd_{g}" for g in GROUPES]]], axis=1).loc[:lim]
    hw = hebdo(quot, quot.columns)
    dates = t.index.union([cible])
    norm = normale_5ans(hw, dates)

    # semaine cible : ce qui est connu à l'émission (observé puis prévu)
    jours = pd.date_range(cible - pd.Timedelta(days=6), cible)
    connu = pd.concat([info[["hdd", "cdd"]], info_reg[[f"hdd_{g}" for g in GROUPES]]], axis=1).reindex(jours)
    if connu.isna().any().any():
        raise ValueError("météo de la semaine cible incomplète")
    sem = hw.reindex(t.index)
    sem.loc[cible] = connu.sum()
    feats = _features(sem, norm)

    app = feats.loc[:derniere].join(t[["ecart", "semaine"]]).dropna()
    if len(app) < N_MIN:
        raise ValueError("pas assez d'historique pour l'ajustement")
    Xm = np.column_stack([np.ones(len(app))] + [app[c].to_numpy() for c in COLS_METEO])
    y = app["ecart"].to_numpy()
    res = pd.Series(y - Xm @ _mco(Xm, y), index=app.index)  # ce que la météo n'explique pas

    # biais : résidu de la semaine précédente et moyenne des 3 d'avant, semaines contiguës seulement
    r = res.reindex(pd.date_range(res.index[0], derniere, freq="W-FRI"))
    lag1, lag2 = r.shift(1), r.shift(2).rolling(3).mean()
    app2 = app.assign(r1=lag1.reindex(app.index), r2=lag2.reindex(app.index)).dropna()
    cols = ("r1", "r2") + COLS_METEO
    X = np.column_stack([np.ones(len(app2))] + [app2[c].to_numpy() for c in cols])
    y2 = app2["ecart"].to_numpy()
    coef = _mco(X, y2)
    resid = y2 - X @ coef

    xc = feats.loc[cible]
    x = np.array([1.0, r.iloc[-1], r.iloc[-4:-1].mean()] + [xc[c] for c in COLS_METEO])
    if np.isnan(x).any():
        raise ValueError("résidus des semaines précédentes indisponibles")
    point = m5_cible + float(x @ coef)

    # incertitude : résidus leave-one-out (hors échantillon, exacts en MCO), puis taille de l'erreur
    h = np.einsum("ij,ij->i", X @ np.linalg.pinv(X.T @ X), X)
    loo = resid / (1 - h)
    froid_sud = max(float(xc["dh_SC"]), 0.0)
    Z = np.column_stack([np.ones(len(app2)), norm.loc[app2.index, "hdd"].to_numpy() / 100,
                         np.clip(app2["dh_SC"].to_numpy(), 0, None) / 50])
    g = _mco(Z, np.abs(loo))
    echelle = np.clip(Z @ g, ECHELLE_MIN, None)
    echelle_cible = max(float(np.array([1.0, norm.loc[cible, "hdd"] / 100, froid_sud / 50]) @ g), ECHELLE_MIN)
    u = loo / echelle
    q = point + echelle_cible * (np.quantile(u, _s.QUANTILES) - np.median(u))
    return {
        "nom": NOM_MODELE,
        "quantiles": _s._fmt(q),
        "semaine_a_risque": bool(froid_sud > SEUIL_FROID_SUD),
        "parametres": {
            "froid_anormal_sud_hdd": round(froid_sud, 1),
            "erreur_attendue_bcf": round(echelle_cible, 1),
            "residu_semaine_precedente": round(float(x[1]), 2),
            "residu_3_semaines_avant": round(float(x[2]), 2),
            "coef_residu_1": round(float(coef[1]), 4), "coef_residu_2": round(float(coef[2]), 4),
            "ecart_hdd": round(float(xc["dh"]), 1), "ecart_cdd": round(float(xc["dc"]), 1),
            **{f"ecart_hdd_{g}": round(float(xc[f"dh_{g}"]), 1) for g in GROUPES},
            "n_apprentissage": int(len(app2)),
        },
    }
