"""Téléchargement des séries EIA (domaine public, sans clé d'API).

Source : U.S. Energy Information Administration. Les fichiers .xls de l'EIA ont
une feuille « Data 1 » avec trois lignes d'en-tête puis (date, valeur).
"""
from __future__ import annotations

import io
import urllib.request
from pathlib import Path

import pandas as pd

SERIES = {
    # Henry Hub Natural Gas Spot Price, $/MMBtu, quotidien
    "RNGWHHD": "https://www.eia.gov/dnav/ng/hist_xls/RNGWHHDd.xls",
    # Weekly Lower 48 Working Gas in Underground Storage, Bcf, hebdo (vendredi)
    "NW2_EPG0_SWO_R48_BCF": "https://www.eia.gov/dnav/ng/hist_xls/NW2_EPG0_SWO_R48_BCFw.xls",
}

USER_AGENT = "desk-energie-boucle/1.0"


def lire_xls(contenu: bytes) -> pd.Series:
    brut = pd.read_excel(io.BytesIO(contenu), sheet_name="Data 1", header=None, skiprows=3)
    brut = brut.iloc[:, :2].dropna()
    s = pd.Series(pd.to_numeric(brut.iloc[:, 1], errors="coerce").values,
                  index=pd.to_datetime(brut.iloc[:, 0]), name="valeur").dropna()
    s.index.name = "date"
    s = s[~s.index.duplicated(keep="last")].sort_index()
    if s.empty:
        raise ValueError("série EIA vide ou format inattendu")
    return s


def telecharger(code: str, cache: Path | None = None) -> pd.Series:
    """Télécharge une série. `cache` (dossier non versionné) évite de re-télécharger dans un même run."""
    if cache is not None:
        f = Path(cache) / f"{code}.xls"
        if f.exists():
            return lire_xls(f.read_bytes())
    req = urllib.request.Request(SERIES[code], headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        contenu = r.read()
    if cache is not None:
        Path(cache).mkdir(parents=True, exist_ok=True)
        (Path(cache) / f"{code}.xls").write_bytes(contenu)
    return lire_xls(contenu)
