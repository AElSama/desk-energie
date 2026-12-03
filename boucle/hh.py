"""Cible « hh_spot » : prix spot Henry Hub (EIA RNGWHHD), $/MMBtu, environ 5 jours ouvrés.

Définition de la cible (fixée à l'émission, pas de flou possible) :
- date cible = date d'émission + 7 jours calendaires, repoussée au lundi si week-end ;
- valeur réalisée = première observation EIA datée entre la date cible et date cible + 4 jours
  (couvre les jours fériés). Sinon la prévision est « non notable ».

Le modèle n'utilise que les observations datées strictement avant le jour d'émission.

Médiane : marche aléatoire (dernier prix) pour le modèle ET le naïf. La v0 ne prétend
à aucun pouvoir directionnel ; elle cherche à mieux calibrer l'incertitude.
- naïf  : quantiles empiriques des rendements log à h jours sur 3 ans glissants ;
- modèle: volatilité EWMA (lambda=0.94, RiskMetrics) x quantiles empiriques des rendements
          standardisés à h jours sur 3 ans glissants.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import QUANTILES

CODE = "RNGWHHD"
NOM = "hh_spot"
UNITE = "USD/MMBtu"
LAMBDA = 0.94
FENETRE = 756  # ~3 ans de jours ouvrés
TOLERANCE_JOURS = 4


def date_cible(emise: pd.Timestamp) -> pd.Timestamp:
    c = pd.Timestamp(emise).normalize() + pd.Timedelta(days=7)
    while c.weekday() >= 5:
        c += pd.Timedelta(days=1)
    return c


def _ewma_sigma(r: np.ndarray, lam: float = LAMBDA, amorce: int = 60) -> np.ndarray:
    """sigma[t] = vol estimée après avoir vu r[t] (donc prévision pour t+1)."""
    v = np.empty_like(r)
    v0 = np.var(r[:amorce]) if len(r) >= amorce else np.var(r)
    prev = v0
    for i, x in enumerate(r):
        prev = lam * prev + (1 - lam) * x * x
        v[i] = prev
    return np.sqrt(v)


def _quantiles_centres(x: np.ndarray) -> np.ndarray:
    q = np.quantile(x, QUANTILES)
    return q - np.quantile(x, 0.5)


def prevoir(serie: pd.Series, emise: pd.Timestamp) -> dict:
    emise = pd.Timestamp(emise).normalize()
    s = serie[serie.index < emise].dropna()
    s = s[s > 0]
    if len(s) < FENETRE + 100:
        raise ValueError("historique Henry Hub insuffisant")
    cible = date_cible(emise)
    derniere = s.index[-1]
    h = len(pd.bdate_range(derniere + pd.Timedelta(days=1), cible))
    h = max(h, 1)

    lp = np.log(s.values)
    r = np.diff(lp)
    sig = _ewma_sigma(r)  # sig[i] après r[i], i.e. connu à la date s.index[i+1]

    # rendements à h jours sur la fenêtre glissante (tous connus avant l'émission)
    debut = len(lp) - FENETRE
    idx = np.arange(max(debut, 1), len(lp) - h)
    rh = lp[idx + h] - lp[idx]
    z = rh / (np.sqrt(h) * sig[idx - 1])

    p0 = float(s.iloc[-1])
    q_naif = p0 * np.exp(_quantiles_centres(rh))
    q_mod = p0 * np.exp(np.sqrt(h) * sig[-1] * _quantiles_centres(z))

    return {
        "cible": NOM,
        "unite": UNITE,
        "date_cible": cible.date().isoformat(),
        "horizon_jours_ouvres": int(h),
        "derniere_observation": derniere.date().isoformat(),
        "modele": {"nom": "ewma_rw_v0", "quantiles": _fmt(q_mod)},
        "naif": {"nom": "rw_vol_historique", "quantiles": _fmt(q_naif)},
    }


def realise(serie: pd.Series, prevision: dict) -> tuple[float, str] | None:
    c = pd.Timestamp(prevision["date_cible"])
    fen = serie[(serie.index >= c) & (serie.index <= c + pd.Timedelta(days=TOLERANCE_JOURS))].dropna()
    if fen.empty:
        return None
    return float(fen.iloc[0]), fen.index[0].date().isoformat()


def notable_apres(prevision: dict) -> pd.Timestamp:
    """Date après laquelle on abandonne si aucune observation n'est publiée."""
    return pd.Timestamp(prevision["date_cible"]) + pd.Timedelta(days=TOLERANCE_JOURS + 30)


def emission_valide(emise: pd.Timestamp, prevision: dict) -> bool:
    e = pd.Timestamp(emise)
    if e.tzinfo is not None:
        e = e.tz_convert("UTC").tz_localize(None)
    return e.normalize() < pd.Timestamp(prevision["date_cible"])


def _fmt(q) -> dict[str, float]:
    return {f"{t:.2f}": round(float(v), 4) for t, v in zip(QUANTILES, q)}
