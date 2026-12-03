import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "outils"))
import garde_fou as gf  # noqa: E402


def ecrire(tmp_path, nom, contenu):
    f = tmp_path / nom
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contenu, encoding="utf-8")
    return str(f)


def test_jeton_ecrit_en_dur_bloque(tmp_path):
    f = ecrire(tmp_path, "collecte.py", 'ENTSOE_TOKEN = "3f9a1c2e-77b4-4d1e-9a0b-12c4d5e6f7a8"\n')  # garde-fou: ok
    assert gf.verifier([f], "public", False)


def test_lecture_environnement_acceptee(tmp_path):
    f = ecrire(
        tmp_path,
        "collecte.py",
        'import os\nENTSOE_TOKEN = os.environ["ENTSOE_TOKEN"]\napi_key = os.getenv("AGSI_API_KEY")\n'
        "token: ${{ secrets.ENTSOE_TOKEN }}\n",
    )
    assert gf.verifier([f], "public", False) == []


def test_jeton_github_bloque_meme_sans_nom(tmp_path):
    f = ecrire(tmp_path, "notes.md", "voir ghp_" + "a1B2" * 9 + "\n")
    assert gf.verifier([f], "prive", False)


def test_marqueur_faux_positif(tmp_path):
    f = ecrire(tmp_path, "doc.md", "password = abc12345678  # garde-fou: ok\n")
    assert gf.verifier([f], "public", False) == []


def test_fichier_env_bloque_partout(tmp_path):
    f = ecrire(tmp_path, ".env", "X=1\n")
    assert gf.verifier([f], "prive", False)
    ex = ecrire(tmp_path, ".env.example", "ENTSOE_TOKEN=\n")
    assert gf.verifier([ex], "public", False) == []


def test_prix_bruts_bloques_en_public_seulement(tmp_path):
    f = ecrire(tmp_path, "donnees/derivees/courbe.csv", "date,produit,prix_reglement_eur_mwh\n2027-01-04,TTF-M-2027-02,31.2\n")
    assert gf.verifier([f], "public", False)
    assert gf.verifier([f], "prive", False) == []


def test_prix_source_bourse_bloque(tmp_path):
    f = ecrire(tmp_path, "x.csv", "date,source,prix_eur_mwh\n2027-01-04,EEX,31.2\n")
    assert gf.verifier([f], "public", False)


def test_serie_derivee_acceptee(tmp_path):
    f = ecrire(tmp_path, "spread.csv", "date,spread_ete_hiver_eur_mwh,source\n2027-01-04,2.1,calcul desk\n")
    assert gf.verifier([f], "public", False) == []


def test_dossier_brut_bloque(tmp_path):
    f = ecrire(tmp_path, "donnees/brutes/eex.csv", "a\n1\n")
    assert gf.verifier([f], "public", False)
