"""Degrés-jours NOAA/CPC (domaine public), pondérés pour le gaz, observés et prévus.

Source : NOAA Climate Prediction Center, https://ftp.cpc.ncep.noaa.gov/htdocs/degree_days/weighted/
- observés : daily_data/<année>/<fichier>, une ligne par région, une colonne par jour ;
- prévus   : daily_forecasts_7day/<aaaa>/<mm>/<jj>/<fichier>, prévision NDFD « émise 00 UTC J »
             pour J..J+6, mise en ligne vers 15:00 UTC le jour J.
On garde la ligne CONUS de deux fichiers : HDD pondérés « Utility Gas » (clients chauffés au gaz)
et CDD pondérés population (climatisation, donc gaz brûlé en centrale).

Règle anti look-ahead, identique en production et en backtest (`connu_a`) : à l'émission E
(06:15 UTC), on n'utilise que les observations des jours <= E-3 (constaté : le fichier du jour
E est mis à jour vers 08:00 UTC avec J-2) et les prévisions émises au plus tard le jour E-1.
"""
from __future__ import annotations

import io
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

BASE = "https://ftp.cpc.ncep.noaa.gov/htdocs/degree_days/weighted"
FICHIERS = {"hdd": "UtilityGas.Heating.txt", "cdd": "Population.Cooling.txt"}
SOURCE = "NOAA Climate Prediction Center (CPC), degrés-jours pondérés, domaine public"
USER_AGENT = "desk-energie-boucle/1.0"
RETARD_OBS_JOURS = 3
RETARD_PREV_JOURS = 1


def lire_cpc(texte: str) -> pd.Series:
    """Ligne CONUS d'un fichier CPC (observé ou prévu) -> série datée."""
    lignes = [l.strip() for l in texte.splitlines() if "|" in l]
    entete = next(l for l in lignes if l.startswith("Region|")).split("|")[1:]
    conus = next(l for l in lignes if l.startswith("CONUS|")).split("|")[1:]
    dates, vals = [], []
    for d, v in zip(entete, conus):
        try:
            x = float(v)
        except ValueError:
            continue
        if d.isdigit() and len(d) == 8 and x >= 0:  # valeurs manquantes codées -999, -9999...
            dates.append(pd.Timestamp(d))
            vals.append(x)
    if not dates:
        raise ValueError("fichier CPC sans données CONUS")
    return pd.Series(vals, index=pd.DatetimeIndex(dates), dtype=float)


def _get(url: str, cache: Path | None, nom: str, garder: bool) -> str | None:
    f = Path(cache) / nom if cache is not None else None
    if f is not None and f.exists():
        t = f.read_text()
        return t or None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as r:
            t = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        t = ""  # jour absent de l'archive : on le note pour ne pas redemander
    if f is not None and garder:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(t)
    return t or None


def observes(debut: int, fin: int, cache: Path | None = None) -> pd.DataFrame:
    """Degrés-jours observés CONUS, colonnes hdd, cdd. L'année en cours n'est jamais figée en cache."""
    annee_courante = pd.Timestamp.now(tz="UTC").year
    morceaux = {k: [] for k in FICHIERS}
    for a in range(debut, fin + 1):
        for k, nom in FICHIERS.items():
            t = _get(f"{BASE}/daily_data/{a}/{nom}", cache, f"obs/{a}/{nom}", garder=a < annee_courante)
            if t:
                morceaux[k].append(lire_cpc(t))
    return pd.DataFrame({k: pd.concat(v) for k, v in morceaux.items()}).sort_index()


def prevision(jour: pd.Timestamp, cache: Path | None = None) -> pd.DataFrame | None:
    """Prévision émise le jour `jour` (00 UTC, en ligne vers 15 UTC), ou None si absente de l'archive."""
    j = pd.Timestamp(jour)
    out = {}
    for k, nom in FICHIERS.items():
        t = _get(f"{BASE}/daily_forecasts_7day/{j:%Y/%m/%d}/{nom}", cache, f"prev/{j:%Y%m%d}/{nom}", garder=True)
        try:
            out[k] = lire_cpc(t) if t else None
        except ValueError:
            out[k] = None
        if out[k] is None:
            return None
    return pd.DataFrame(out).dropna()


def connu_a(emise: pd.Timestamp, obs: pd.DataFrame, previsions: dict) -> pd.DataFrame:
    """Meilleure information disponible à l'émission, jour par jour, avec la provenance.

    previsions : {date d'émission de la prévision: DataFrame}. Pour chaque jour, l'observation si
    elle est publiée (jour <= E-3), sinon la prévision la plus récente émise au plus tard E-1.
    """
    e = pd.Timestamp(emise)
    if e.tzinfo is not None:
        e = e.tz_convert("UTC").tz_localize(None)
    e = e.normalize()
    lim_obs = e - pd.Timedelta(days=RETARD_OBS_JOURS)
    o = obs.loc[:lim_obs].copy()
    o["source"] = "observe"
    parts = [o]
    for jour in sorted((j for j in previsions if j <= e - pd.Timedelta(days=RETARD_PREV_JOURS)), reverse=True):
        p = previsions[jour]
        if p is None:
            continue
        deja = pd.concat(parts).index
        p = p.loc[~p.index.isin(deja) & (p.index > lim_obs)].copy()
        p["source"] = f"prevision_{jour:%Y-%m-%d}"
        parts.append(p)
    return pd.concat(parts).sort_index()


def previsions_utiles(emise: pd.Timestamp, cache: Path | None = None, n: int = 3) -> dict:
    """Les n dernières prévisions émises au plus tard E-1 (assez pour couvrir E-2..E+5)."""
    e = pd.Timestamp(emise)
    if e.tzinfo is not None:
        e = e.tz_convert("UTC").tz_localize(None)
    e = e.normalize()
    return {e - pd.Timedelta(days=k): prevision(e - pd.Timedelta(days=k), cache)
            for k in range(RETARD_PREV_JOURS, RETARD_PREV_JOURS + n)}


def somme_semaine(info: pd.DataFrame, fin: pd.Timestamp) -> tuple[float, float, int] | None:
    """Somme hdd, cdd sur les 7 jours se terminant le vendredi `fin`, et nombre de jours prévus."""
    jours = pd.date_range(fin - pd.Timedelta(days=6), fin)
    w = info.reindex(jours)
    if w[["hdd", "cdd"]].isna().any().any():
        return None
    n_prev = int((w["source"] != "observe").sum()) if "source" in w else 0
    return float(w["hdd"].sum()), float(w["cdd"].sum()), n_prev


def hebdo_observe(obs: pd.DataFrame) -> pd.DataFrame:
    """Sommes hebdomadaires observées (semaines samedi -> vendredi, comme le stockage EIA)."""
    w = obs[["hdd", "cdd"]].resample("W-FRI").agg(["sum", "count"])
    out = pd.DataFrame({"hdd": w[("hdd", "sum")], "cdd": w[("cdd", "sum")]})
    complet = (w[("hdd", "count")] == 7) & (w[("cdd", "count")] == 7)
    return out[complet]


def m5_meteo(hebdo: pd.DataFrame, date: pd.Timestamp) -> tuple[float, float]:
    """Moyenne des 5 mêmes semaines que la moyenne 5 ans du stockage (même appariement)."""
    vals = []
    for k in range(1, 6):
        c = date - pd.DateOffset(years=k)
        i = hebdo.index.get_indexer([c], method="nearest")[0]
        if i < 0 or abs((hebdo.index[i] - c).days) > 3:
            return float("nan"), float("nan")
        vals.append(hebdo.iloc[i][["hdd", "cdd"]].values)
    m = np.mean(vals, axis=0)
    return float(m[0]), float(m[1])
