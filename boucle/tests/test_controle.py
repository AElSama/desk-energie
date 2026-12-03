import json
from datetime import date

from boucle import controle

JEUDI, VENDREDI, LUNDI, SAMEDI = date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 5)
OK = {"workflow_runs": [{"created_at": "2026-12-03T06:20:00Z", "conclusion": "success"}]}


def _hh(racine, emise):
    d = racine / "previsions" / "hh_spot"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{emise[:10]}.json").write_text(json.dumps({"emise_le_utc": emise}), encoding="utf-8")


def _stock(racine, semaine):
    d = racine / "previsions" / "stockage_l48"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"semaine-{semaine}.json").write_text("{}", encoding="utf-8")


def test_vendredi_precedent():
    assert controle.vendredi_precedent(LUNDI) == date(2026, 12, 4)
    assert controle.vendredi_precedent(JEUDI) == date(2026, 11, 27)
    assert controle.vendredi_precedent(VENDREDI) == date(2026, 11, 27)


def test_jeudi_complet(tmp_path):
    _hh(tmp_path, "2026-12-03T06:16:00+00:00")
    _stock(tmp_path, "2026-11-27")
    assert controle.controler(tmp_path, OK, JEUDI) == []


def test_jeudi_rien_publie(tmp_path):
    p = controle.controler(tmp_path, OK, JEUDI)
    assert len(p) == 2 and "Henry Hub" in p[0] and "semaine-2026-11-27.json" in p[1]


def test_vendredi_rattrapage_hh_et_stockage_pas_encore_exige(tmp_path):
    runs = {"workflow_runs": [{"created_at": "2026-12-04T06:20:00Z", "conclusion": "success"}]}
    _hh(tmp_path, "2026-12-04T06:16:00+00:00")
    assert controle.controler(tmp_path, runs, VENDREDI) == []


def test_hh_trop_ancienne(tmp_path):
    _hh(tmp_path, "2026-11-26T06:16:00+00:00")
    _stock(tmp_path, "2026-11-27")
    assert any("Henry Hub" in x for x in controle.controler(tmp_path, OK, JEUDI))


def test_run_echoue_ou_absent(tmp_path):
    _stock(tmp_path, "2026-12-04")
    rate = {"workflow_runs": [{"created_at": "2026-12-07T06:20:00Z", "conclusion": "failure",
                               "html_url": "https://x/1"}]}
    assert "failure" in controle.controler(tmp_path, rate, LUNDI)[0]
    assert "aucun run" in controle.controler(tmp_path, {"workflow_runs": []}, LUNDI)[0]
    relance = {"workflow_runs": rate["workflow_runs"] + [{"created_at": "2026-12-07T08:00:00Z",
                                                          "conclusion": "success"}]}
    assert controle.controler(tmp_path, relance, LUNDI) == []


def test_week_end_silencieux(tmp_path):
    assert controle.controler(tmp_path, {"workflow_runs": []}, SAMEDI) == []


def test_main_code_de_sortie(tmp_path, monkeypatch):
    monkeypatch.setattr(controle, "RACINE", tmp_path)
    (tmp_path / "runs.json").write_text(json.dumps({"workflow_runs": []}), encoding="utf-8")
    rap = tmp_path / "r.md"
    assert controle.main(["--runs", str(tmp_path / "runs.json"), "--rapport", str(rap), "--jour", "2026-12-07"]) == 1
    assert "aucun run" in rap.read_text(encoding="utf-8")
