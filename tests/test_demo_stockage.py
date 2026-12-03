"""Le moteur JavaScript de la démo de stockage (vitrine/stockage/moteur.js) contre le package de recherche
gas_storage (valeurs figées dans reference_gas_storage.json par generer_reference.py).

- Intrinsèque et deltas intrinsèques : même problème exact, écart < 1e-5.
- sigma -> 0 : la valeur totale du treillis est l'intrinsèque.
- Valeur totale : le LSMC forward est une borne basse ; le treillis doit être au-dessus (à 2 IC95 près)
  et à moins de 4 %.
- Cohérence interne : la passe avant (cash-flows espérés sous la politique) redonne la valeur arrière.
Nécessite Node.js (présent sur les runners GitHub) ; sinon le test est ignoré.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parent.parent / "vitrine" / "stockage"
NODE = shutil.which("node")

SCRIPT = r"""
const M = require(process.argv[1]); const R = require(process.argv[2]);
const out = R.cas.map((c) => {
  const courbe = M.courbeStylisee(R.date_val, R.n_mois, c.niveau, c.ecart);
  const r = M.valoriser({dateVal: R.date_val, debut: R.debut, fin: R.fin, courbe, sigma: c.sigma, kappa: c.kappa,
    joursInj: c.jours_inj, joursSout: c.jours_sout, coutInj: R.cout_inj_usd_mmbtu, coutSout: R.cout_sout_usd_mmbtu,
    fuel: R.fuel, r: R.r, C0: 0});
  return {valeur: r.valeur, intrinseque: r.intrinseque, verif: r.verifAvant,
          deltasIntr: Array.from(r.deltasIntr), deltas: Array.from(r.deltas)};
});
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def resultats():
    if NODE is None:
        pytest.skip("Node.js absent")
    ref = json.loads((DEMO / "reference_gas_storage.json").read_text(encoding="utf-8"))
    p = subprocess.run([NODE, "-e", SCRIPT, str(DEMO / "moteur.js"), str(DEMO / "reference_gas_storage.json")],
                       capture_output=True, text=True, check=True, timeout=120)
    return ref["cas"], json.loads(p.stdout)


def test_intrinseque_identique(resultats):
    for c, r in zip(*resultats):
        assert r["intrinseque"] == pytest.approx(c["intrinseque"], abs=1e-5)
        assert r["deltasIntr"] == pytest.approx(c["deltas_intrinseque"], abs=1e-5)


def test_sigma_nul_donne_intrinseque(resultats):
    for c, r in zip(*resultats):
        if c["sigma"] < 0.01:
            assert r["valeur"] == pytest.approx(r["intrinseque"], rel=1e-6)


def test_total_encadre_par_lsmc(resultats):
    for c, r in zip(*resultats):
        assert r["valeur"] >= c["lsmc_total"] - 2 * c["lsmc_ic95"], c
        assert r["valeur"] <= c["lsmc_total"] * 1.04, c


def test_passe_avant_coherente(resultats):
    for _, r in zip(*resultats):
        assert r["verif"] == pytest.approx(r["valeur"], rel=1e-9)


def test_deltas_proches_du_lsmc(resultats):
    # les deltas LSMC (trajectoriels, 20 000 chemins) sont bruités : tolérance 0,07 par contrat, hors sigma -> 0
    # (cas dégénéré : mois de prix égaux, la répartition entre eux est arbitraire).
    for c, r in zip(*resultats):
        if c["sigma"] >= 0.01:
            assert r["deltas"] == pytest.approx(c["deltas_lsmc"], abs=0.07), c
