import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def serie_hh():
    rng = np.random.default_rng(0)
    idx = pd.bdate_range("2012-01-02", "2026-12-01")
    vol = 0.03 * np.exp(0.5 * np.sin(np.arange(len(idx)) / 200))
    lp = np.log(3.0) + np.cumsum(rng.standard_normal(len(idx)) * vol)
    return pd.Series(np.exp(lp), index=idx)


@pytest.fixture
def serie_stock():
    rng = np.random.default_rng(1)
    idx = pd.date_range("2010-01-01", "2026-11-20", freq="W-FRI")
    t = np.arange(len(idx))
    flux = -60 * np.cos(2 * np.pi * t / 52.18) + rng.standard_normal(len(idx)) * 20
    return pd.Series(2500 + np.cumsum(flux), index=idx)
