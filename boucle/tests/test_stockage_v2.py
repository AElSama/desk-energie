import numpy as np
import pandas as pd
import pytest

from boucle import meteo, meteo_regions, registre, stockage, stockage_v2

ENTETE = "Product: x\nRegions: y\nWeights: Utility Gas\n"


def test_lire_regions_et_groupes_eia():
    lignes = "".join(f"{i}|{i}|{10 * i}|-9999|99\n" for i in range(1, 10))
    t = ENTETE + "Region|20261203|20261204|20261205|Total\n" + lignes + "CONUS|5|50|-999|99\n"
    df = meteo_regions.lire_regions(t)
    assert list(df.columns[:2]) == ["1", "2"] and "CONUS" in df
    assert pd.Timestamp("2026-12-05") not in df.index            # valeurs manquantes ignorées
    g = meteo_regions.grouper(df, "hdd")
    assert g.loc["2026-12-03", "hdd_E"] == pytest.approx((1 + 2 + 5) / 3)
    assert g.loc["2026-12-04", "hdd_SC"] == pytest.approx(65.0)
    with pytest.raises(ValueError):
        meteo_regions.lire_regions(ENTETE + "Region|20261203\nCONUS|5\n")


def _obs(fin="2026-11-30", graine=0):
    rng = np.random.default_rng(graine)
    idx = pd.date_range("2008-01-01", fin)
    doy = idx.dayofyear.values
    base = np.clip(20 * np.cos(2 * np.pi * (doy - 15) / 365.25) + 10 + rng.normal(0, 4, len(idx)), 0, None)
    conus = pd.DataFrame({"hdd": base, "cdd": np.clip(-base + 12, 0, None)}, index=idx)
    reg = pd.DataFrame({f"hdd_{g}": np.clip(base + k, 0, None) for k, g in enumerate(meteo_regions.GROUPES)},
                       index=idx)
    reg = reg.join(pd.DataFrame({f"cdd_{g}": conus["cdd"] for g in meteo_regions.GROUPES}))
    return conus, reg


def _stock(conus):
    """Stock synthétique dont l'écart à la normale suit la météo (pour que le modèle ait quelque chose à apprendre)."""
    w = conus["hdd"].resample("W-FRI").sum()
    idx = pd.date_range("2010-01-01", "2026-11-20", freq="W-FRI")
    t = np.arange(len(idx))
    flux = -60 * np.cos(2 * np.pi * t / 52.18) - 0.8 * (w.reindex(idx).values - w.reindex(idx).mean())
    return pd.Series(2500 + np.cumsum(flux), index=idx)


def test_v2_n_utilise_pas_le_futur():
    conus, reg = _obs()
    stock = _stock(conus)
    e = pd.Timestamp("2024-03-08T06:15Z")
    lim = pd.Timestamp("2024-03-05")
    coupe = stock.loc[:"2024-03-01"]
    info = meteo.connu_a(e, conus, {})
    info = pd.concat([info, conus.loc["2024-03-06":"2024-03-08"].assign(source="prevision_x")]).sort_index()
    info_reg = pd.concat([reg.loc[:lim], reg.loc["2024-03-06":"2024-03-08"]]).sort_index()
    p1 = stockage_v2.prevoir(coupe, e, info, conus.loc[:lim], info_reg, reg.loc[:lim])
    # futur brouillé dans les observations et table complète : la prévision ne doit pas bouger
    c2, r2 = conus.copy(), reg.copy()
    c2.loc[c2.index > lim] *= 3.0
    r2.loc[r2.index > lim] *= 0.2
    p2 = stockage_v2.prevoir(coupe, e, info, c2, info_reg, r2, table=stockage._table(stock))
    assert p1 == p2
    q = list(p1["quantiles"].values())
    assert q == sorted(q) and p1["nom"] == stockage_v2.NOM_MODELE
    assert p1["parametres"]["n_apprentissage"] >= stockage_v2.N_MIN


def test_v2_refuse_une_semaine_cible_incomplete():
    conus, reg = _obs()
    stock = _stock(conus)
    e = pd.Timestamp("2024-03-08T06:15Z")
    lim = pd.Timestamp("2024-03-05")
    info = meteo.connu_a(e, conus, {})          # pas de prévision : 3 jours manquants
    with pytest.raises(ValueError):
        stockage_v2.prevoir(stock.loc[:"2024-03-01"], e, info, conus.loc[:lim], reg.loc[:lim], reg.loc[:lim])


def test_challenger_note_a_cote_du_modele(tmp_path, serie_stock):
    now = pd.Timestamp("2026-11-16T06:00Z")
    p = stockage.prevoir(serie_stock.loc[:"2026-11-13"], now)
    p["challenger"] = {**p["modele"], "nom": stockage_v2.NOM_MODELE}
    registre.ecrire(tmp_path, p, now, stockage.CODE)
    df = registre.noter(tmp_path, stockage.NOM, serie_stock, pd.Timestamp("2026-11-27T06:00Z"))
    r = df.iloc[0]
    assert r["statut"] == "notee" and r["modele_challenger"] == stockage_v2.NOM_MODELE
    assert r["pinball_challenger"] == pytest.approx(r["pinball_modele"])
    texte = registre.resume({stockage.NOM: df}, pd.Timestamp("2026-11-27T06:00Z"))
    assert "période d'essai" in texte and stockage_v2.NOM_MODELE in texte
    # sans challenger : colonnes vides, pas de section
    p.pop("challenger")
    registre.ecrire(tmp_path / "b", p, now, stockage.CODE)
    df2 = registre.noter(tmp_path / "b", stockage.NOM, serie_stock, pd.Timestamp("2026-11-27T06:00Z"))
    assert df2["pinball_challenger"].isna().all()
    assert "période d'essai" not in registre.resume({stockage.NOM: df2}, pd.Timestamp("2026-11-27T06:00Z"))


def test_v2_froid_au_sud_elargit_et_signale():
    conus, reg = _obs()
    stock = _stock(conus)
    e = pd.Timestamp("2024-01-19T06:15Z")
    lim = pd.Timestamp("2024-01-16")
    info = pd.concat([meteo.connu_a(e, conus, {}),
                      conus.loc["2024-01-17":"2024-01-19"].assign(source="prevision_x")]).sort_index()
    info_reg = reg.loc[:"2024-01-19"].copy()
    normal = stockage_v2.prevoir(stock.loc[:"2024-01-12"], e, info, conus.loc[:lim], info_reg, reg.loc[:lim])
    info_reg.loc["2024-01-13":"2024-01-19", "hdd_SC"] += 20.0     # +140 degrés-jours sur la semaine au sud
    froid = stockage_v2.prevoir(stock.loc[:"2024-01-12"], e, info, conus.loc[:lim], info_reg, reg.loc[:lim])
    largeur = lambda p: p["quantiles"]["0.90"] - p["quantiles"]["0.10"]  # noqa: E731
    assert not normal["semaine_a_risque"] and froid["semaine_a_risque"]
    assert froid["parametres"]["froid_anormal_sud_hdd"] > stockage_v2.SEUIL_FROID_SUD
    assert largeur(froid) >= largeur(normal)
