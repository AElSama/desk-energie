"""Règles de score. Plus petit = meilleur pour les pertes ; skill > 0 = mieux que le naïf."""
from __future__ import annotations

import numpy as np


def pinball(quantiles: dict[float, float], realise: float) -> float:
    """Perte quantile moyenne sur les niveaux fournis (≈ CRPS / 2 pour une grille dense)."""
    pertes = []
    for tau, q in quantiles.items():
        e = realise - q
        pertes.append(max(tau * e, (tau - 1) * e))
    return float(np.mean(pertes))


def dans_intervalle(quantiles: dict[float, float], realise: float, bas=0.10, haut=0.90) -> bool:
    return quantiles[bas] <= realise <= quantiles[haut]


def skill(perte_modele: float, perte_naif: float) -> float:
    return float("nan") if perte_naif == 0 else 1.0 - perte_modele / perte_naif
