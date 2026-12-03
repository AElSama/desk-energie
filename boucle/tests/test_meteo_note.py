from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from boucle import meteo, note, registre, stockage, vitrine

ENTETE = "Product: x\nRegions: y\nWeights: Utility Gas\n"


def test_lire_cpc_garde_conus_et_ignore_les_manquants():
    t = ENTETE + "Region|20261203|20261204|20261205|Total\n1|23|19|14|56\nCONUS|16|-9999|13|29\n"
    s = meteo.lire_cpc(t)
    assert list(s.index) == [pd.Timestamp("2026-12-03"), pd.Timestamp("2026-12-05")]
    assert list(s.values) == [16.0, 13.0]


def _obs(fin="2026-12-02"):
    idx = pd.date_range("2008-01-01", fin)
    doy = idx.dayofyear.values
    hdd = np.clip(20 * np.cos(2 * np.pi * (doy - 15) / 365.25) + 10, 0, None)
    return pd.DataFrame({"hdd": hdd, "cdd": np.clip(-hdd + 12, 0, None)}, index=idx)


def test_connu_a_respecte_les_delais_de_publication():
    obs = _obs()
    e = pd.Timestamp("2026-12-04T06:15Z")
    futur = pd.DataFrame({"hdd": [99.0] * 7, "cdd": [0.0] * 7}, index=pd.date_range("2026-12-04", periods=7))
    veille = pd.DataFrame({"hdd": [5.0] * 7, "cdd": [0.0] * 7}, index=pd.date_range("2026-12-03", periods=7))
    info = meteo.connu_a(e, obs, {pd.Timestamp("2026-12-04"): futur, pd.Timestamp("2026-12-03"): veille})
    assert info.loc[:"2026-12-01", "source"].eq("observe").all()      # observé jusqu'à E-3
    assert (info.loc["2026-12-03":, "hdd"] == 5.0).all()                # prévision du jour E ignorée
    assert "2026-12-02" not in info.index.strftime("%Y-%m-%d")          # ni observé ni prévu : absent


def test_stockage_meteo_n_utilise_pas_le_futur(serie_stock):
    obs = _obs("2026-11-30")
    hebdo = meteo.hebdo_observe(obs)
    coupe = serie_stock.loc[:"2024-03-01"]
    e = pd.Timestamp("2024-03-08T06:15Z")
    info = meteo.connu_a(e, obs, {})
    complet = pd.concat([info, obs.loc["2024-03-06":"2024-03-08"].assign(source="prevision_x")]).sort_index()
    p1 = stockage.prevoir(coupe, e, meteo=(complet, hebdo.loc[:"2024-03-05"]))
    table = stockage.table_meteo(stockage._table(serie_stock), hebdo)
    p2 = stockage.prevoir(coupe, e, table=table, meteo=(complet, hebdo))
    assert p1 == p2
    assert p1["modele"]["nom"] == "m5_anomalie_meteo_v1"
    assert p1["modele"]["parametres"]["jours_meteo_prevus"] == 3
    # sans météo de la semaine cible : repli sur le modèle v0
    p3 = stockage.prevoir(coupe, e, meteo=(info, hebdo.loc[:"2024-03-05"]))
    assert p3["modele"]["nom"] == "m5_anomalie_v0"


def test_note_hebdo_ecrite_une_fois_et_affichee(tmp_path, serie_stock):
    now = pd.Timestamp("2026-11-16T06:00Z")
    p = stockage.prevoir(serie_stock.loc[:"2026-11-13"], now)
    registre.ecrire(tmp_path, p, now, stockage.CODE)
    (tmp_path / "scores").mkdir()
    registre.noter(tmp_path, stockage.NOM, serie_stock, pd.Timestamp("2026-11-27T06:00Z")).to_csv(
        tmp_path / "scores" / "stockage_l48.csv", index=False)
    vendredi = datetime(2026, 11, 27, 6, 15, tzinfo=timezone.utc)
    assert note.ecrire(tmp_path, datetime(2026, 11, 26, 6, 15, tzinfo=timezone.utc)) is None  # jeudi
    f = note.ecrire(tmp_path, vendredi)
    texte = f.read_text(encoding="utf-8")
    assert "Cible 2026-11-20 : réalisé" in texte and "trop" not in texte.lower()
    assert "achat ou de vente" in texte
    for mot in ("acheter", "vendre", "recommand"):
        assert mot not in texte.lower().replace("recommandation d'achat", "")
    lundi = datetime(2026, 11, 30, 6, 15, tzinfo=timezone.utc)
    assert note.ecrire(tmp_path, lundi) is None                          # moins de 6 jours : rien
    assert f.read_text(encoding="utf-8") == texte
    h = vitrine.construire(tmp_path, tmp_path / "_site").read_text(encoding="utf-8")
    assert "Note hebdomadaire" in h and (tmp_path / "_site/notes/hebdo" / f.name).exists()


@pytest.mark.parametrize("semaine,attendu", [
    ("2026-11-27", "2026-12-03 10:30"),  # semaine normale : jeudi
    ("2026-11-20", "2026-11-25 12:00"),  # Thanksgiving le jeudi : mercredi midi
    ("2026-11-06", "2026-11-13 10:30"),  # Veterans Day le mercredi : vendredi
    ("2025-12-19", "2025-12-29 12:00"),  # fermeture fédérale décidée au dernier moment
])
def test_calendrier_eia_suit_le_calendrier_publie(semaine, attendu):
    from boucle import calendrier_eia
    pub = calendrier_eia.publication(pd.Timestamp(semaine)).tz_convert("America/New_York")
    assert pub.strftime("%Y-%m-%d %H:%M") == attendu


def test_backtest_n_emet_qu_apres_la_vraie_publication():
    from boucle import backtest, calendrier_eia
    for L in pd.date_range("2016-01-01", "2026-11-27", freq="W-FRI"):
        e = backtest.emission_stockage(L)
        assert calendrier_eia.publication(L) < e < stockage.limite_emission(L + pd.Timedelta(days=7))
    # Veterans Day 2026 : rapport le vendredi 13 novembre, donc émission le lundi 16
    assert backtest.emission_stockage(pd.Timestamp("2026-11-06")) == pd.Timestamp("2026-11-16T06:15Z")


def test_limite_emission_semaine_de_ferie():
    # rapport de la semaine du 2026-11-20 le mercredi 25 à midi (Thanksgiving) : limite mercredi 14:00 UTC
    assert stockage.limite_emission(pd.Timestamp("2026-11-20")) == pd.Timestamp("2026-11-25T14:00Z")
    assert stockage.limite_emission(pd.Timestamp("2026-11-27")) == pd.Timestamp("2026-12-03T14:00Z")
