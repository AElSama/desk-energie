"""Indice de valeur du stockage : lecture STEO, cycle, cas à solution connue, publication en ajout seul."""
import io
import json
import math
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("gas_storage.market")

from boucle import indice_stockage as I  # noqa: E402
from boucle.garde import verifier_indice  # noqa: E402


def _steo_xlsx(avec_date: bool) -> bytes:
    """Fichier au format STEO : en-tête (titre, années, mois), lignes de séries, codes en colonne 0."""
    mois = pd.date_range("2025-01-01", "2027-12-01", freq="MS")
    lignes = [["Table of Contents", "Table 1.  U.S. Energy Markets Summary"] + [None] * len(mois),
              [None, "U.S. Energy Information Administration  |  Short-Term Energy Outlook  - November 2026"]
              + [None] * len(mois),
              ["Forecast date:" if avec_date else None, None] + [m.year if m.month == 1 else None for m in mois],
              ["Thursday, November 5, 2026" if avec_date else None, None] + [m.strftime("%b") for m in mois],
              [None, "Prices"] + [None] * len(mois),
              ["WTIPUUS", "WTI"] + [70.0] * len(mois),
              ["NGHHUUS", "(dollars per million Btu)"] + [3.0 + 0.5 * math.cos(2 * math.pi * (m.month - 1) / 12)
                                                         for m in mois]]
    buf = io.BytesIO()
    pd.DataFrame(lignes).to_excel(buf, sheet_name="1tab", header=False, index=False)
    return buf.getvalue()


@pytest.mark.parametrize("avec_date", [True, False])
def test_lire_steo(avec_date):
    s = I.lire_steo(_steo_xlsx(avec_date))
    assert s["millesime"] == "2026-11"
    assert s["courbe"].index[0] == pd.Timestamp("2025-01-01") and len(s["courbe"]) == 36
    assert s["courbe"][pd.Timestamp("2027-01-01")] == pytest.approx(3.5)
    valo = I.date_valorisation(s["millesime"], s["date_prevision"])
    # date imprimée si elle existe, sinon premier jeudi du mois
    assert valo == date(2026, 11, 5)
    assert s["date_prevision"] == (date(2026, 11, 5) if avec_date else None)


def test_cycle_a_maturite_constante():
    assert I.cycle(date(2026, 11, 5)) == (date(2026, 12, 1), date(2027, 12, 1))
    assert I.cycle(date(2026, 12, 31)) == (date(2027, 1, 1), date(2028, 1, 1))


def _deux_niveaux():
    """Courbe à deux niveaux : 2 $ de février à septembre 2027, 4 $ d'octobre 2027 à janvier 2028."""
    valo = date(2027, 1, 15)
    mois = [date(2027, m, 1) for m in range(2, 13)] + [date(2028, 1, 1)]
    prix = np.array([2.0 if m.month <= 9 and m.year == 2027 else 4.0 for m in mois])
    return valo, mois, prix


@pytest.mark.parametrize("r", [0.0, 0.04])
def test_intrinseque_solution_connue(r, monkeypatch):
    """Remplir sur les 120 derniers jours bon marché, vider sur les 60 premiers jours chers :
    1,94 $/MMBtu exactement si r = 0. Au pas quotidien (gas_storage), la même stratégie actualisée au
    jour près ; la DP mensuelle de l'indice doit retrouver les deux."""
    monkeypatch.setitem(I.PARAMS, "r", r)
    valo, mois, prix = _deux_niveaux()
    fac = I._facility()
    d = math.exp(-r / 365)
    oct1 = (date(2027, 10, 1) - valo).days
    ventes = sum(d ** m * (4.0 - fac.cost_out) / fac.wd_days for m in range(oct1, oct1 + fac.wd_days))
    achats = sum(d ** m * (2.0 * (1 + fac.fuel_in) + fac.cost_in) / fac.inj_days
                 for m in range(oct1 - fac.inj_days, oct1))
    assert I.intrinseque_quotidienne(valo, mois, prix) == pytest.approx(ventes - achats, abs=1e-9)
    if r == 0:
        assert I.intrinseque(valo, mois, prix) == pytest.approx(1.94, abs=1e-12)
    else:  # flux mensuels actualisés au milieu du mois : écart de timing seulement
        assert I.intrinseque(valo, mois, prix) == pytest.approx(ventes - achats, rel=2e-3)


def test_rolling_intrinsic_sans_vol_egale_intrinseque_et_vol_ajoute_de_la_valeur():
    valo, mois, prix = _deux_niveaux()
    intr = I.intrinseque(valo, mois, prix)
    v0, ic0 = I.rolling_intrinsic(valo, mois, prix, kappa=5.0, sigma=1e-6, N=50)
    assert v0 == pytest.approx(intr, abs=1e-6) and ic0 < 1e-6
    v, ic = I.rolling_intrinsic(valo, mois, prix, kappa=2.0, sigma=0.8, N=400)
    assert v > intr + 2 * ic  # stratégie qui contient l'intrinsèque : la volatilité ne peut qu'ajouter
    # graine fixe : reproductible au bit près
    assert I.rolling_intrinsic(valo, mois, prix, 2.0, 0.8, N=400) == (v, ic)


def _spot_ou(fin="2026-11-04", kappa=10.0, sigma=0.6, graine=0):
    rng = np.random.default_rng(graine)
    idx = pd.bdate_range("2022-01-03", fin)
    dt = 1 / 252
    y = np.zeros(len(idx))
    for i in range(1, len(idx)):
        y[i] = y[i - 1] * (1 - kappa * dt) + sigma * math.sqrt(dt) * rng.standard_normal()
    return pd.Series(3.0 * np.exp(y), index=idx)


def test_calculer_sans_fuite_et_coherent(monkeypatch):
    monkeypatch.setitem(I.PARAMS, "N", 300)
    steo = I.lire_steo(_steo_xlsx(True))
    spot = _spot_ou(fin="2026-12-01")
    rec = I.calculer(steo, spot, maintenant=datetime(2026, 11, 10, tzinfo=timezone.utc))
    # calage : uniquement le spot antérieur à la valorisation
    k2, _ = I.calibrer(spot[spot.index < "2026-11-05"], date(2026, 11, 5))
    assert rec["kappa_par_an"] == pytest.approx(k2, abs=1e-4)
    assert rec["total_usd_mmbtu"] == pytest.approx(rec["intrinseque_usd_mmbtu"] + rec["extrinseque_usd_mmbtu"],
                                                   abs=2e-4)
    assert rec["intrinseque_usd_mmbtu"] > 0
    assert abs(rec["controle_intrinseque_ecart_rel"]) <= I.PARAMS["tolerance_controle"]
    assert rec["cycle_debut"] == "2026-12-01" and rec["methodologie"] == I.METHODOLOGIE
    assert not any(k.startswith("prix") for k in rec)


def test_publication_en_ajout_seul_et_csv(tmp_path):
    rec = {"indice": I.NOM, "millesime_steo": "2026-11", "total_usd_mmbtu": 1.0}
    f = I.ecrire(tmp_path, rec)
    assert f == tmp_path / "indice" / "stockage_hh" / "2026-11.json"
    assert I.ecrire(tmp_path, {**rec, "total_usd_mmbtu": 9.9}) is None
    assert json.loads(f.read_text())["total_usd_mmbtu"] == 1.0
    csv = I.regenerer_csv(tmp_path)
    df = pd.read_csv(csv)
    assert list(df.columns) == I.COLONNES and len(df) == 1
    assert not any(c.startswith("prix") or c in ("close", "settlement") for c in df.columns)
    # la garde exige la preuve et un nom cohérent avec le contenu
    assert any("OpenTimestamps" in e for e in verifier_indice(tmp_path, None))
    assert verifier_indice(tmp_path, None, exiger_ots=False) == []
    (tmp_path / "indice" / "stockage_hh" / "2026-10.json").write_text(json.dumps(rec))
    assert any("incohérent" in e for e in verifier_indice(tmp_path, None, exiger_ots=False))
