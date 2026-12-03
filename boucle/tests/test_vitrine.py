import csv
import json
from datetime import datetime, timezone

from boucle import vitrine

Q = ["0.05", "0.10", "0.25", "0.50", "0.75", "0.90", "0.95"]


def _prev(racine, nom, date_cible, tag):
    d = racine / "previsions" / "hh_spot"
    d.mkdir(parents=True, exist_ok=True)
    q = {t: 3.0 + i * 0.1 for i, t in enumerate(Q)}
    doc = {"emise_le_utc": "2026-12-03T06:15:00+00:00", "cible": "hh_spot", "date_cible": date_cible,
           "modele": {"quantiles": q}, "naif": {"quantiles": q}}
    (d / nom).write_text(json.dumps(doc), encoding="utf-8")
    if tag:
        (d / f"{nom}.ots").write_bytes(b"\x00ots" + tag + b"\x00")


def test_statut_preuve(tmp_path):
    f = tmp_path / "a.json.ots"
    assert vitrine.statut_preuve(f) == "absente"
    f.write_bytes(vitrine.TAG_EN_ATTENTE)
    assert vitrine.statut_preuve(f) == "en_attente"
    f.write_bytes(vitrine.TAG_EN_ATTENTE + vitrine.TAG_BITCOIN)
    assert vitrine.statut_preuve(f) == "bitcoin"


def test_page_sans_aucune_prevision(tmp_path):
    f = vitrine.construire(tmp_path, tmp_path / "_site", datetime(2026, 12, 3, tzinfo=timezone.utc))
    h = f.read_text(encoding="utf-8")
    assert "Aucune prévision émise" in h and "Procédure de vérification" in h
    assert vitrine.NOTE_STOCKAGE in h and "storage_research_note.pdf" in h


def test_page_avec_scores_et_copie_des_preuves(tmp_path):
    _prev(tmp_path, "2026-12-03.json", "2026-12-10", vitrine.TAG_BITCOIN)
    _prev(tmp_path, "2026-12-10.json", "2026-12-17", vitrine.TAG_EN_ATTENTE)
    (tmp_path / "scores").mkdir()
    with open(tmp_path / "scores" / "hh_spot.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["fichier", "statut", "realise", "pinball_modele", "pinball_naif",
                                           "dans_80_modele", "dans_80_naif"])
        w.writeheader()
        w.writerow({"fichier": "2026-12-03.json", "statut": "notee", "realise": 3.25, "pinball_modele": 0.04,
                    "pinball_naif": 0.05, "dans_80_modele": True, "dans_80_naif": True})
        w.writerow({"fichier": "2026-12-10.json", "statut": "en_attente"})
    sortie = tmp_path / "_site"
    h = vitrine.construire(tmp_path, sortie).read_text(encoding="utf-8")
    assert "+20,0%" in h                       # skill = 1 - 0.04/0.05
    assert "ancrée dans Bitcoin" in h and "en attente du bloc" in h
    assert "échantillon insuffisant pour conclure" in h
    for f in ("2026-12-03.json", "2026-12-03.json.ots", "2026-12-10.json.ots"):
        assert (sortie / "previsions" / "hh_spot" / f).exists()
    # la copie est identique octet pour octet : la preuve reste vérifiable depuis la page
    assert (sortie / "previsions/hh_spot/2026-12-03.json").read_bytes() == \
        (tmp_path / "previsions/hh_spot/2026-12-03.json").read_bytes()


def test_alerte_trop_beau():
    s = {"notees": 12, "en_attente": 0, "total": 12, "skill": 0.4, "couv_modele": 0.8, "couv_naif": 0.8}
    assert "résultat inhabituel" in vitrine.tuiles("hh_spot", s)


def _p(realise, h=5, qm=None, qn=None):
    qm = qm or {t: 3.0 + (float(t) - 0.5) for t in Q}
    qn = qn or {t: 3.0 + 2 * (float(t) - 0.5) for t in Q}
    doc = {"emise_le_utc": "2026-12-03T06:15:00+00:00", "cible": "hh_spot", "date_cible": "2026-12-10",
           "horizon_jours_ouvres": h, "modele": {"quantiles": qm}, "naif": {"quantiles": qn}}
    return vitrine.Prevision("hh_spot", "x.json", doc, "0" * 64, "bitcoin",
                             {"statut": "notee", "realise": str(realise)})


def test_plage_binomiale():
    lo, hi = vitrine.plage_binomiale(30, 0.8)
    assert (lo, hi) == (20, 27)   # B(30 ; 0,8) : P(X<=19) = 2,6 %, P(X>=28) = 4,4 %
    assert vitrine.plage_binomiale(1, 0.8) == (0, 1)


def test_calibration_cas_connu():
    # médiane 3,0 ; réalisé 3,0 : dans tous les intervalles, sous les quantiles >= 50 %
    l = vitrine.calibration([_p(3.0), _p(3.0)])
    assert len(l) == 1 and l[0]["n"] == 2 and l[0]["horizon"] == "5 j. ouvrés"
    assert l[0]["couv80 %_modele"] == 1.0 and l[0]["sous_modele"]["0.25"] == 0.0 and l[0]["sous_modele"]["0.50"] == 1.0
    assert l[0]["verdict80"] == "trop tôt pour conclure"
    # pinball modèle : moyenne de (1-tau)*|q-3| pour tau>0,5 et tau*|q-3| pour tau<0,5, |q-3| = |tau-0,5|
    attendu = sum(min(float(t), 1 - float(t)) * abs(float(t) - 0.5) for t in Q) / 7
    assert abs(l[0]["pinball_modele"] - attendu) < 1e-12
    assert abs(l[0]["pinball_naif"] - 2 * attendu) < 1e-12 and abs(l[0]["skill"] - 0.5) < 1e-12


def test_calibration_par_horizon_et_verdict():
    prevs = [_p(3.0, h=5) for _ in range(30)] + [_p(9.0, h=6)]
    l = vitrine.calibration(prevs)
    assert [x["horizon"] for x in l] == ["5 j. ouvrés", "6 j. ouvrés", "tous horizons"]
    assert l[0]["verdict80"] == "intervalles trop larges"   # 30/30 dedans, hors de [20 ; 27]
    assert l[2]["n"] == 31 and l[1]["couv80 %_modele"] == 0.0
    h = vitrine.carte_calibration("hh_spot", prevs)
    assert "Calibration par horizon" in h and "Trop tôt pour conclure" not in h


def test_calibration_vide():
    assert "Trop tôt pour conclure" in vitrine.carte_calibration("hh_spot", [])
