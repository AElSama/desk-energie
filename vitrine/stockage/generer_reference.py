"""Valeurs de référence de la démo de stockage, calculées par le package gas_storage
(dépôt public AElSama/gas-storage-optimal-switching) sur la même courbe stylisée que la démo.

    pip install "git+https://github.com/AElSama/gas-storage-optimal-switching"
    python vitrine/stockage/generer_reference.py

Écrit `reference_gas_storage.json` à côté de ce fichier. Le test
`boucle/tests/test_demo_stockage.py` compare le moteur JavaScript de la démo à ces valeurs.
Aucun prix de bourse : la courbe est une sinusoïde paramétrée (niveau, écart janvier-juillet).
"""
from __future__ import annotations

import json
import math
import time
from datetime import date
from pathlib import Path

import numpy as np
from gas_storage import greeks as GK
from gas_storage import market as MK

ICI = Path(__file__).resolve().parent
DATE_VAL, DEBUT, FIN = date(2026, 12, 1), date(2027, 4, 1), date(2028, 4, 1)
N_MOIS = 16

# (sigma, kappa, jours_inj, jours_sout, niveau, ecart)
CAS = [
    (0.001, 13.0, 120, 60, 3.0, 1.5),   # sigma -> 0 : la valeur doit être l'intrinsèque
    (0.78, 13.0, 120, 60, 3.0, 1.5),    # cas de base (calage robuste sur le spot HH)
    (0.50, 30.0, 120, 60, 3.0, 1.5),
    (1.50, 5.0, 120, 60, 3.0, 1.5),
    (0.78, 13.0, 90, 45, 3.0, 1.5),
    (0.78, 13.0, 180, 30, 3.0, 0.5),
]


def courbe_stylisee(niveau: float, ecart: float) -> MK.ForwardCurve:
    mois, prix = [], []
    for k in range(N_MOIS):
        y = DATE_VAL.year + (DATE_VAL.month - 1 + k) // 12
        mo = (DATE_VAL.month - 1 + k) % 12          # 0 = janvier
        mois.append(date(y, mo + 1, 1))
        prix.append(niveau + ecart / 2 * math.cos(2 * math.pi * mo / 12))
    return MK.ForwardCurve(DATE_VAL, mois, np.array(prix), source="stylisée")


def main() -> None:
    out = {"date_val": DATE_VAL.isoformat(), "debut": DEBUT.isoformat(), "fin": FIN.isoformat(),
           "n_mois": N_MOIS, "r": 0.04, "cout_inj_usd_mmbtu": 0.02, "cout_sout_usd_mmbtu": 0.02,
           "fuel": 0.01, "lsmc": {"N": 2000, "N_eval": 20000, "graines": [83, 84], "base": "hat, degré 3, 13 nœuds"},
           "cas": []}
    for sigma, kappa, ji, jw, niveau, ecart in CAS:
        t0 = time.time()
        courbe = courbe_stylisee(niveau, ecart)
        fac = MK.Facility(inj_days=ji, wd_days=jw, cost_in=0.02, cost_out=0.02, fuel_in=0.01, C0=0.0)
        res = MK.value_split(courbe, fac, DATE_VAL, DEBUT, FIN, kappa, sigma, r=0.04, N=2000, N_eval=20000)
        d_intr = GK.intrinsic_deltas(res["phys"], fac, courbe, res["schedule"])
        d_lsmc = GK.pathwise_deltas(res["phys"], res["lsmc"]["cont_coefs"], courbe, fac.fuel_in)["delta"]
        out["cas"].append({
            "sigma": sigma, "kappa": kappa, "jours_inj": ji, "jours_sout": jw, "niveau": niveau, "ecart": ecart,
            "intrinseque": round(res["intrinsic"], 6), "lsmc_total": round(res["total"], 6),
            "lsmc_ic95": round(res["ci95"], 6), "lsmc_extrinseque": round(res["extrinsic"], 6),
            "deltas_intrinseque": [round(float(v), 6) for v in d_intr],
            "deltas_lsmc": [round(float(v), 6) for v in d_lsmc],
        })
        print(f"sigma={sigma} kappa={kappa} {ji}/{jw} écart={ecart}: intr={res['intrinsic']:.4f} "
              f"lsmc={res['total']:.4f}±{res['ci95']:.4f} ({time.time() - t0:.0f} s)")
    (ICI / "reference_gas_storage.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n",
                                                    encoding="utf-8")


if __name__ == "__main__":
    main()
