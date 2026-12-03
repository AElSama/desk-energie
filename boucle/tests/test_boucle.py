import json
import subprocess

import numpy as np
import pandas as pd
import pytest

from boucle import hh, registre, stockage
from boucle.garde import verifier
from boucle.score import pinball


def test_pinball_mediane_egale_demi_erreur_absolue():
    assert pinball({0.5: 3.0}, 5.0) == pytest.approx(1.0)
    assert pinball({0.1: 0.0, 0.9: 10.0}, 5.0) == pytest.approx(0.5)


def test_date_cible_repousse_le_weekend():
    assert hh.date_cible(pd.Timestamp("2026-12-03")) == pd.Timestamp("2026-12-10")
    assert hh.date_cible(pd.Timestamp("2026-12-05")) == pd.Timestamp("2026-12-14")


def test_hh_n_utilise_pas_le_futur(serie_hh):
    e = pd.Timestamp("2025-06-12")
    p1 = hh.prevoir(serie_hh, e)
    p2 = hh.prevoir(serie_hh[serie_hh.index < e], e)
    assert p1 == p2
    q = list(p1["modele"]["quantiles"].values())
    assert q == sorted(q)
    assert p1["modele"]["quantiles"]["0.50"] == pytest.approx(serie_hh[serie_hh.index < e].iloc[-1], rel=1e-3)


def test_hh_realise_et_tolerance(serie_hh):
    p = hh.prevoir(serie_hh, pd.Timestamp("2025-06-12"))
    assert hh.realise(serie_hh, p)[1] == "2025-06-19"
    trou = serie_hh.drop(pd.bdate_range("2025-06-19", "2025-06-30"))
    assert hh.realise(trou, p) is None


def test_stockage_n_utilise_pas_le_futur(serie_stock):
    coupe = serie_stock.loc[:"2024-03-01"]
    p1 = stockage.prevoir(coupe)
    table = stockage._table(serie_stock)
    p2 = stockage.prevoir(coupe, table=table)
    assert p1 == p2
    assert p1["semaine_cible"] == "2024-03-08"


def test_stockage_refuse_apres_publication(serie_stock):
    # semaine cible 2026-11-27, rapport le jeudi 2026-12-03
    stockage.prevoir(serie_stock, pd.Timestamp("2026-12-03T13:59Z"))
    with pytest.raises(ValueError):
        stockage.prevoir(serie_stock, pd.Timestamp("2026-12-03T14:00Z"))


def test_ecriture_jamais_ecrasee(tmp_path, serie_stock):
    now = pd.Timestamp("2026-11-30T06:00Z")
    p = stockage.prevoir(serie_stock, now)
    f = registre.ecrire(tmp_path, p, now, stockage.CODE)
    assert f is not None
    contenu = f.read_text()
    assert registre.ecrire(tmp_path, p, now + pd.Timedelta(days=1), stockage.CODE) is None
    assert f.read_text() == contenu


def test_notation_bout_en_bout(tmp_path, serie_stock):
    now = pd.Timestamp("2026-11-16T06:00Z")
    p = stockage.prevoir(serie_stock.loc[:"2026-11-13"], now)
    registre.ecrire(tmp_path, p, now, stockage.CODE)
    df = registre.noter(tmp_path, stockage.NOM, serie_stock, pd.Timestamp("2026-12-01T06:00Z"))
    assert df.loc[0, "statut"] == "notee"
    attendu = serie_stock.loc["2026-11-20"] - serie_stock.loc["2026-11-13"]
    assert df.loc[0, "realise"] == pytest.approx(attendu)


def _git(d, *a):
    subprocess.run(["git", *a], cwd=d, check=True, capture_output=True)


def test_garde_refuse_modification(tmp_path, serie_stock):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "README").write_text("x")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "init")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    now = pd.Timestamp("2026-11-30T06:00Z")
    f = registre.ecrire(tmp_path, stockage.prevoir(serie_stock, now), now, stockage.CODE)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "prevision")
    assert verifier(tmp_path, base, exiger_ots=False) == []
    base2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    doc = json.loads(f.read_text())
    doc["modele"]["quantiles"]["0.50"] = 0.0
    f.write_text(json.dumps(doc))
    _git(tmp_path, "commit", "-qam", "triche")
    assert any("seuls les ajouts" in e for e in verifier(tmp_path, base2, exiger_ots=False))


def test_garde_refuse_antidatage(tmp_path, serie_stock):
    now = pd.Timestamp("2026-11-30T06:00Z")
    f = registre.ecrire(tmp_path, stockage.prevoir(serie_stock, now), now, stockage.CODE)
    doc = json.loads(f.read_text())
    doc["emise_le_utc"] = "2026-12-04T00:00:00+00:00"
    f.write_text(json.dumps(doc))
    assert any("après la limite" in e for e in verifier(tmp_path, None, exiger_ots=False))


def test_garde_exige_ots_et_accepte_sa_completion(tmp_path, serie_stock):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "README").write_text("x")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "init")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    now = pd.Timestamp("2026-11-30T06:00Z")
    f = registre.ecrire(tmp_path, stockage.prevoir(serie_stock, now), now, stockage.CODE)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "sans preuve")
    assert any(".ots" in e for e in verifier(tmp_path, base))
    ots = f.with_name(f.name + ".ots")
    ots.write_bytes(b"en attente")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "preuve")
    assert verifier(tmp_path, base) == []
    base2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    ots.write_bytes(b"complete")
    _git(tmp_path, "commit", "-qam", "upgrade")
    assert verifier(tmp_path, base2) == []
