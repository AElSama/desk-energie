"""Usage :
    python -m boucle prevoir   # émet les prévisions dues (n'écrase jamais rien)
    python -m boucle horodater # ancre les nouvelles prévisions (OpenTimestamps) et complète les preuves
    python -m boucle noter     # recalcule scores/*.csv et scores/README.md
    python -m boucle note      # note publique hebdo dans notes/hebdo/ (vendredi, lundi en rattrapage)
    python -m boucle backtest  # backtest walk-forward (affiché, non publié)
    python -m pytest boucle/tests
    python -m boucle garde --base <sha>   # vérifie que previsions/ est en ajout seul
    python -m boucle vitrine --sortie _site  # page publique (prévisions, scores, preuves)
    python -m boucle indice    # indice de valeur du stockage : publie le millésime STEO s'il est nouveau
    python -m boucle indice --reconstituer 2011-01:2026-11   # historique depuis les archives EIA
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from . import backtest, eia, hh, horodatage, indice_stockage, meteo, meteo_regions, note, stockage, stockage_v2
from .garde import verifier
from .registre import CIBLES, ecrire, lire_toutes, noter, resume

RACINE = Path(__file__).resolve().parent.parent
CACHE = RACINE / "boucle" / ".cache"
JOURS_EMISSION_HH = (3, 4)  # jeudi, vendredi en rattrapage (l'EIA met le spot à jour le mercredi)


def _maintenant(args) -> pd.Timestamp:
    return pd.Timestamp(args.maintenant, tz="UTC") if args.maintenant else pd.Timestamp.now(tz="UTC")


def cmd_prevoir(args) -> int:
    now = _maintenant(args)
    emises = []
    # Henry Hub : une prévision par semaine, le jeudi (vendredi si le run du jeudi a raté)
    deja = [pd.Timestamp(p["emise_le_utc"]) for _, p in lire_toutes(RACINE, hh.NOM)]
    recente = any((now - d) < pd.Timedelta(days=6) for d in deja)
    if now.weekday() in JOURS_EMISSION_HH and not recente:
        p = hh.prevoir(eia.telecharger(hh.CODE, CACHE), now.tz_localize(None))
        f = ecrire(RACINE, p, now, hh.CODE)
        if f:
            emises.append(f)
    # Stockage : une prévision par semaine cible, dès que la semaine précédente est publiée
    try:
        stock = eia.telecharger(stockage.CODE, CACHE)
        p = stockage.prevoir(stock, now, meteo=_meteo_connue(now))
        ch = _challenger(stock, now)
        if ch is not None:
            p["challenger"] = ch
        f = ecrire(RACINE, p, now, stockage.CODE)
        if f:
            emises.append(f)
    except ValueError as e:
        print(f"stockage : pas de prévision ({e})")
    for f in emises:
        print(f"émise : {f.relative_to(RACINE)}")
    if not emises:
        print("aucune prévision due")
    return 0


def _meteo_connue(now: pd.Timestamp):
    """Degrés-jours NOAA connus à l'émission. En cas d'échec réseau : None, donc modèle v0 (le nom
    du modèle dans la prévision publiée le dit)."""
    try:
        cache = CACHE / "cpc"
        obs = meteo.observes(2009, now.year, cache)
        info = meteo.connu_a(now, obs, meteo.previsions_utiles(now, cache))
        lim = now.tz_localize(None).normalize() - pd.Timedelta(days=meteo.RETARD_OBS_JOURS)
        return info, meteo.hebdo_observe(obs.loc[:lim])
    except Exception as e:  # noqa: BLE001
        print(f"météo NOAA indisponible ({e}) : modèle de stockage sans météo")
        return None


def _challenger(stock: pd.Series, now: pd.Timestamp) -> dict | None:
    """Challenger v2 du stockage (période d'essai), publié à côté du modèle sans le remplacer. Mêmes
    sources NOAA que le v1 ; en cas d'échec, la prévision part sans challenger."""
    try:
        cache = CACHE / "cpc"
        obs = meteo.observes(2009, now.year, cache)
        obs_reg = meteo_regions.observes(2009, now.year, cache)
        info = meteo.connu_a(now, obs, meteo.previsions_utiles(now, cache))
        info_reg = meteo.connu_a(now, obs_reg, meteo_regions.previsions_utiles(now, cache))
        return stockage_v2.prevoir(stock, now, info, obs, info_reg, obs_reg)
    except Exception as e:  # noqa: BLE001
        print(f"challenger v2 du stockage indisponible ({e}) : prévision publiée sans lui")
        return None


def cmd_note(args) -> int:
    f = note.ecrire(RACINE, _maintenant(args))
    print(f"note : {f.relative_to(RACINE)}" if f else "note : rien à écrire aujourd'hui")
    return 0


def cmd_horodater(args) -> int:
    for f in horodatage.horodater_nouvelles(RACINE):
        print(f"horodatée (en attente du bloc Bitcoin) : {f.relative_to(RACINE)}")
    for f in horodatage.completer(RACINE):
        print(f"preuve Bitcoin complète : {f.relative_to(RACINE)}")
    return 0


def cmd_noter(args) -> int:
    now = _maintenant(args)
    (RACINE / "scores").mkdir(exist_ok=True)
    tous = {}
    for nom, mod in CIBLES.items():
        df = noter(RACINE, nom, eia.telecharger(mod.CODE, CACHE), now)
        df.to_csv(RACINE / "scores" / f"{nom}.csv", index=False)
        tous[nom] = df
    (RACINE / "scores" / "README.md").write_text(resume(tous, now), encoding="utf-8")
    print((RACINE / "scores" / "README.md").read_text(encoding="utf-8"))
    return 0


def cmd_backtest(args) -> int:
    print("hh_spot", json.dumps(backtest.backtest_hh(eia.telecharger(hh.CODE, CACHE)), indent=1, default=float))
    stock = eia.telecharger(stockage.CODE, CACHE)
    print("stockage_l48 v0", json.dumps(backtest.backtest_stockage(stock), indent=1, default=float))
    obs = meteo.observes(2009, pd.Timestamp.now().year, CACHE / "cpc")
    print("stockage_l48 v1 météo", json.dumps(backtest.backtest_stockage(stock, obs=obs, cache=CACHE / "cpc"),
                                              indent=1, default=float))
    obs_reg = meteo_regions.observes(2009, pd.Timestamp.now().year, CACHE / "cpc")
    print("stockage_l48 v1 contre challenger v2 (mêmes semaines)",
          json.dumps(backtest.backtest_stockage_v2(stock, obs, obs_reg, cache=CACHE / "cpc"), indent=1, default=float))
    return 0


def cmd_garde(args) -> int:
    erreurs = verifier(RACINE, args.base)
    for e in erreurs:
        print(f"ERREUR : {e}")
    print("garde : OK" if not erreurs else f"garde : {len(erreurs)} erreur(s)")
    return 1 if erreurs else 0


def cmd_indice(args) -> int:
    if args.reconstituer:
        debut, fin = args.reconstituer.split(":")
        nouveaux = indice_stockage.reconstituer(RACINE, CACHE, debut, fin)
    else:
        nouveaux = indice_stockage.mettre_a_jour(RACINE, CACHE)
    for f in nouveaux:
        print(f"indice publié : {f.relative_to(RACINE)}")
    print(f"série : {indice_stockage.regenerer_csv(RACINE).relative_to(RACINE)}")
    return 0


def cmd_vitrine(args) -> int:
    from . import vitrine
    print(f"vitrine : {vitrine.construire(RACINE, Path(args.sortie))}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="boucle")
    ap.add_argument("commande", choices=["prevoir", "horodater", "noter", "note", "backtest", "garde", "vitrine", "indice"])
    ap.add_argument("--sortie", default="_site", help="dossier de sortie de la vitrine")
    ap.add_argument("--base", help="commit de référence pour la garde")
    ap.add_argument("--reconstituer", help="indice : plage de millésimes AAAA-MM:AAAA-MM à reconstituer")
    ap.add_argument("--maintenant", help="horodatage UTC forcé (tests uniquement)")
    args = ap.parse_args(argv)
    return {"prevoir": cmd_prevoir, "horodater": cmd_horodater, "noter": cmd_noter, "note": cmd_note, "backtest": cmd_backtest, "garde": cmd_garde, "vitrine": cmd_vitrine, "indice": cmd_indice}[args.commande](args)


if __name__ == "__main__":
    sys.exit(main())
