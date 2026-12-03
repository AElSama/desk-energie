"""Backtest walk-forward : chaque prévision n'utilise que les données antérieures à son émission.

Ce n'est PAS une preuve (on a pu choisir le modèle en regardant le passé). La preuve, ce sont
les prévisions publiées et horodatées dans previsions/, notées dans scores/.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import calendrier_eia, hh, meteo, stockage
from .score import dans_intervalle, pinball


def _q(d: dict) -> dict[float, float]:
    return {float(k): v for k, v in d["quantiles"].items()}


def _resume(lignes: list[dict]) -> dict:
    df = pd.DataFrame(lignes)
    return {
        "n": len(df),
        "pinball_modele": df["pm"].mean(),
        "pinball_naif": df["pn"].mean(),
        "skill_pinball": 1 - df["pm"].mean() / df["pn"].mean(),
        "mae_modele": df["em"].abs().mean(),
        "mae_naif": df["en"].abs().mean(),
        "couverture80_modele": df["cm"].mean(),
        "couverture80_naif": df["cn"].mean(),
        "part_semaines_modele_meilleur": (df["pm"] < df["pn"]).mean(),
    }


def backtest_hh(serie: pd.Series, debut="2016-01-01", fin=None, frequence="W-WED") -> dict:
    fin = fin or (serie.index[-1] - pd.Timedelta(days=12))
    lignes = []
    for e in pd.date_range(debut, fin, freq=frequence):
        p = hh.prevoir(serie, e)
        r = hh.realise(serie, p)
        if r is None:
            continue
        y = r[0]
        qm, qn = _q(p["modele"]), _q(p["naif"])
        lignes.append(dict(pm=pinball(qm, y), pn=pinball(qn, y), em=y - qm[0.5], en=y - qn[0.5],
                           cm=dans_intervalle(qm, y), cn=dans_intervalle(qn, y)))
    return _resume(lignes)


def emission_stockage(L: pd.Timestamp) -> pd.Timestamp:
    """Premier run de la boucle (jours ouvrés, 06:15 UTC) après la publication réelle du rapport de la
    semaine L : en général le vendredi, mais le jeudi, le lundi ou plus tard les semaines de férié."""
    pub = calendrier_eia.publication(L)
    e = pub.normalize() + pd.Timedelta(hours=6, minutes=15)
    while e <= pub or e.weekday() >= 5:
        e += pd.Timedelta(days=1)
    return e


def backtest_stockage(stock: pd.Series, debut="2016-01-01", obs: pd.DataFrame | None = None,
                      cache=None, detail: list | None = None) -> dict:
    """Avec `obs` (degrés-jours observés) : modèle v1 météo, information limitée à meteo.connu_a."""
    stock = stock.dropna().sort_index()
    table = stockage._table(stock)
    hebdo = None
    if obs is not None:
        hebdo = meteo.hebdo_observe(obs)
        table = stockage.table_meteo(table, hebdo)
    lignes = []
    for i, L in enumerate(stock.index[:-1]):
        if L < pd.Timestamp(debut):
            continue
        e = emission_stockage(L)
        arg = None
        if obs is not None:
            info = meteo.connu_a(e, obs, meteo.previsions_utiles(e, cache))
            arg = (info, hebdo.loc[:e.tz_localize(None) - pd.Timedelta(days=meteo.RETARD_OBS_JOURS)])
        try:
            p = stockage.prevoir(stock.loc[:L], e, table=table, meteo=arg)
        except ValueError:
            continue
        if detail is not None:
            detail.append(p)
        r = stockage.realise(stock, p)
        if r is None:
            continue
        y = r[0]
        qm, qn = _q(p["modele"]), _q(p["naif"])
        lignes.append(dict(pm=pinball(qm, y), pn=pinball(qn, y), em=y - qm[0.5], en=y - qn[0.5],
                           cm=dans_intervalle(qm, y), cn=dans_intervalle(qn, y)))
    return _resume(lignes)


def backtest_stockage_v2(stock: pd.Series, obs: pd.DataFrame, obs_reg: pd.DataFrame, cache=None,
                         debut="2016-01-01") -> dict:
    """Challenger v2 (stockage_v2) contre le v1, sur les mêmes semaines. Entrées tronquées à l'émission :
    observations jusqu'à E-3, prévisions NOAA émises au plus tard E-1, stock publié jusqu'à L."""
    from . import meteo_regions, stockage_v2

    stock = stock.dropna().sort_index()
    table = stockage._table(stock)
    hebdo = meteo.hebdo_observe(obs)
    table_v1 = stockage.table_meteo(table, hebdo)
    v1, v2 = [], []
    for L in stock.index[:-1]:
        if L < pd.Timestamp(debut):
            continue
        e = emission_stockage(L)
        lim = e.tz_localize(None).normalize() - pd.Timedelta(days=meteo.RETARD_OBS_JOURS)
        info = meteo.connu_a(e, obs, meteo.previsions_utiles(e, cache))
        try:
            info_reg = meteo.connu_a(e, obs_reg, meteo_regions.previsions_utiles(e, cache))
            p = stockage.prevoir(stock.loc[:L], e, table=table_v1, meteo=(info, hebdo.loc[:lim]))
            c = stockage_v2.prevoir(stock.loc[:L], e, info, obs.loc[:lim], info_reg, obs_reg.loc[:lim],
                                    table=table.loc[:L])
        except ValueError:
            continue
        r = stockage.realise(stock, p)
        if r is None or p["modele"]["nom"] != "m5_anomalie_meteo_v1":
            continue
        y = r[0]
        qn = _q(p["naif"])
        for lignes, q in ((v1, _q(p["modele"])), (v2, _q(c))):
            lignes.append(dict(pm=pinball(q, y), pn=pinball(qn, y), em=y - q[0.5], en=y - qn[0.5],
                               cm=dans_intervalle(q, y), cn=dans_intervalle(qn, y)))
    return {"v1": _resume(v1), "v2": _resume(v2)}
