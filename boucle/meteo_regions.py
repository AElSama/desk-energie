"""Degrés-jours NOAA/CPC par grande région (domaine public), pour le challenger v2 du stockage.

Mêmes fichiers que meteo.py (HDD pondérés « Utility Gas », CDD pondérés population), mais on garde
aussi les 9 divisions de recensement, regroupées comme les régions du rapport de stockage EIA :
- E  (East)          : divisions 1 Nouvelle-Angleterre, 2 Middle Atlantic, 5 South Atlantic ;
- MW (Midwest)       : 3 East North Central, 4 West North Central ;
- SC (South Central) : 6 East South Central, 7 West South Central (Texas, Louisiane) ;
- W  (Mountain + Pacific) : 8 Mountain, 9 Pacific.
Moyenne simple des divisions d'un groupe (chaque fichier est déjà pondéré à l'intérieur des divisions).

Même règle anti look-ahead que meteo.py : à l'émission E, observations jusqu'à E-3 et prévisions
NOAA émises au plus tard E-1 (meteo.connu_a s'applique tel quel à ces tableaux).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import meteo as _meteo

GROUPES = {"E": ("1", "2", "5"), "MW": ("3", "4"), "SC": ("6", "7"), "W": ("8", "9")}
DIVISIONS = tuple(str(i) for i in range(1, 10))


def lire_regions(texte: str) -> pd.DataFrame:
    """Fichier CPC (observé ou prévu) -> une colonne par division 1..9 et CONUS, une ligne par jour."""
    lignes = [l.strip() for l in texte.splitlines() if "|" in l]
    entete = next(l for l in lignes if l.startswith("Region|")).split("|")[1:]
    cols = {}
    for l in lignes:
        p = l.split("|")
        if p[0] not in DIVISIONS and p[0] != "CONUS":
            continue
        v = {}
        for d, x in zip(entete, p[1:]):
            try:
                f = float(x)
            except ValueError:
                continue
            if d.isdigit() and len(d) == 8 and f >= 0:  # manquants codés -999, -9999...
                v[pd.Timestamp(d)] = f
        cols[p[0]] = pd.Series(v, dtype=float)
    if not cols or any(d not in cols for d in DIVISIONS):
        raise ValueError("fichier CPC sans les 9 divisions")
    return pd.DataFrame(cols).sort_index()


def grouper(df: pd.DataFrame, prefixe: str) -> pd.DataFrame:
    """Divisions -> groupes EIA, colonnes `<prefixe>_E`, `<prefixe>_MW`..."""
    return pd.DataFrame({f"{prefixe}_{g}": df[list(div)].mean(axis=1, skipna=False) for g, div in GROUPES.items()})


def _tableau(textes: dict[str, str | None]) -> pd.DataFrame | None:
    parts = []
    for k, t in textes.items():
        if not t:
            return None
        try:
            parts.append(grouper(lire_regions(t), k))
        except (ValueError, StopIteration):
            return None
    out = pd.concat(parts, axis=1).dropna()
    return out if len(out) else None


def observes(debut: int, fin: int, cache: Path | None = None) -> pd.DataFrame:
    """Degrés-jours observés par groupe, colonnes hdd_E..hdd_W, cdd_E..cdd_W."""
    annee_courante = pd.Timestamp.now(tz="UTC").year
    morceaux = []
    for a in range(debut, fin + 1):
        textes = {k: _meteo._get(f"{_meteo.BASE}/daily_data/{a}/{nom}", cache, f"obs/{a}/{nom}",
                                 garder=a < annee_courante) for k, nom in _meteo.FICHIERS.items()}
        t = _tableau(textes)
        if t is not None:
            morceaux.append(t)
    out = pd.concat(morceaux).sort_index()
    return out[~out.index.duplicated(keep="last")]


def prevision(jour: pd.Timestamp, cache: Path | None = None) -> pd.DataFrame | None:
    """Prévision par groupe émise le jour `jour` (mêmes fichiers et même cache que meteo.prevision)."""
    j = pd.Timestamp(jour)
    textes = {k: _meteo._get(f"{_meteo.BASE}/daily_forecasts_7day/{j:%Y/%m/%d}/{nom}", cache,
                             f"prev/{j:%Y%m%d}/{nom}", garder=True) for k, nom in _meteo.FICHIERS.items()}
    return _tableau(textes)


def previsions_utiles(emise: pd.Timestamp, cache: Path | None = None, n: int = 3) -> dict:
    e = pd.Timestamp(emise)
    if e.tzinfo is not None:
        e = e.tz_convert("UTC").tz_localize(None)
    e = e.normalize()
    return {e - pd.Timedelta(days=k): prevision(e - pd.Timedelta(days=k), cache)
            for k in range(_meteo.RETARD_PREV_JOURS, _meteo.RETARD_PREV_JOURS + n)}
