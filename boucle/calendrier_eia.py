"""Date de publication du rapport hebdomadaire de stockage de gaz de l'EIA (Weekly Natural Gas Storage Report).

Règle publique (https://ir.eia.gov/ngs/schedule.html) : jeudi 10:30 heure de New York, sauf
- férié fédéral le jeudi : mercredi 12:00 ;
- férié fédéral le mardi ou le mercredi : vendredi 10:30 ;
- fermetures décidées au dernier moment, listées dans EXCEPTIONS (relevées sur la page de l'EIA).
Un férié le lundi ne décale rien. Fériés : 5 U.S.C. 6103 via pandas (reportés au vendredi ou au
lundi quand ils tombent un week-end).
"""
from __future__ import annotations

from functools import lru_cache

import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

ET = "America/New_York"

# semaine (vendredi de fin) -> publication, heure de New York
EXCEPTIONS = {
    "2025-01-03": "2025-01-08 12:00",  # journée de deuil national (président Carter)
    "2025-12-19": "2025-12-29 12:00",  # fermeture fédérale des 24 et 26 décembre 2025
}


@lru_cache(maxsize=1)
def _feries() -> frozenset:
    return frozenset(USFederalHolidayCalendar().holidays("2000-01-01", "2040-12-31"))


def publication(semaine: pd.Timestamp) -> pd.Timestamp:
    """Instant (UTC) de publication du rapport couvrant la semaine finissant le vendredi `semaine`."""
    semaine = pd.Timestamp(semaine).normalize()
    exc = EXCEPTIONS.get(f"{semaine:%Y-%m-%d}")
    if exc:
        return pd.Timestamp(exc).tz_localize(ET).tz_convert("UTC")
    jeudi = semaine + pd.Timedelta(days=6)
    f = _feries()
    if jeudi in f:
        jour, heure = jeudi - pd.Timedelta(days=1), "12:00"
    elif jeudi - pd.Timedelta(days=1) in f or jeudi - pd.Timedelta(days=2) in f:
        jour, heure = jeudi + pd.Timedelta(days=1), "10:30"
    else:
        jour, heure = jeudi, "10:30"
    return pd.Timestamp(f"{jour:%Y-%m-%d} {heure}").tz_localize(ET).tz_convert("UTC")
