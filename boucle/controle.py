"""Alerte du matin : chaque jour ouvré vers midi (Paris), vérifie que la boucle a tourné et que les
prévisions dues sont publiées sur main. Sinon, code de sortie 1 et rapport en Markdown : le workflow
`alerte-matin.yml` ouvre alors une issue (notification par mail) et échoue.

    python -m boucle.controle --runs runs.json --rapport rapport.md [--jour 2026-12-03]

Bibliothèque standard uniquement (pas besoin d'installer pandas pour ce contrôle).

Ce qui est attendu le jour ouvré J (dates UTC) :
- un run réussi du workflow « Boucle de prévisions » daté de J ;
- jeudi et vendredi : une prévision Henry Hub émise dans les 6 derniers jours (le jeudi, ou le
  vendredi en rattrapage) ;
- lundi à jeudi : la prévision de stockage de la semaine close le vendredi précédent (émise dès le
  vendredi, au plus tard avant le rapport du jeudi 14:00 UTC). Le vendredi on ne la réclame pas
  encore : la semaine précédente peut être publiée en retard (jours fériés US).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
WORKFLOW = "Boucle de prévisions"


def vendredi_precedent(j: date) -> date:
    """Dernier vendredi strictement avant j (j lui-même exclu)."""
    return j - timedelta(days=(j.weekday() - 4) % 7 or 7)


def _hh_recente(racine: Path, j: date) -> bool:
    for f in (racine / "previsions" / "hh_spot").glob("*.json"):
        try:
            emise = datetime.fromisoformat(json.loads(f.read_text(encoding="utf-8"))["emise_le_utc"]).date()
        except (ValueError, KeyError):
            continue
        if j - timedelta(days=6) < emise <= j:
            return True
    return False


def prevision_manquantes(racine: Path, j: date) -> list[str]:
    manque = []
    if j.weekday() in (3, 4) and not _hh_recente(racine, j):
        manque.append(f"Henry Hub : aucune prévision émise entre le {j - timedelta(days=5)} et le {j}.")
    if j.weekday() <= 3:
        v = vendredi_precedent(j)
        f = racine / "previsions" / "stockage_l48" / f"semaine-{v.isoformat()}.json"
        if not f.exists():
            manque.append(f"Stockage : `{f.relative_to(racine).as_posix()}` absente "
                          f"(limite : jeudi {v + timedelta(days=6)} 14:00 UTC).")
    return manque


def run_reussi(runs: dict, j: date) -> tuple[bool, str]:
    """runs = réponse JSON de GET /repos/{depot}/actions/workflows/{fichier}/runs."""
    du_jour = [r for r in runs.get("workflow_runs", []) if r.get("created_at", "")[:10] == j.isoformat()]
    if any(r.get("conclusion") == "success" for r in du_jour):
        return True, ""
    if not du_jour:
        return False, f"{WORKFLOW} : aucun run le {j} (cron non déclenché ou workflow désactivé)."
    r = max(du_jour, key=lambda r: r["created_at"])
    etat = r.get("conclusion") or r.get("status", "?")
    return False, f"{WORKFLOW} : dernier run du jour « {etat} » : {r.get('html_url', '')}"


def controler(racine: Path, runs: dict, j: date) -> list[str]:
    if j.weekday() >= 5:
        return []
    ok, msg = run_reussi(runs, j)
    return ([] if ok else [msg]) + prevision_manquantes(racine, j)


def rapport(problemes: list[str], j: date) -> str:
    lignes = [f"Contrôle du {j} (jour ouvré, avant midi heure de Paris) :", ""]
    lignes += [f"- {p}" for p in problemes]
    lignes += ["", "Pour relancer : onglet Actions, « Boucle de prévisions », Run workflow. La boucle "
               "n'écrase jamais une prévision existante ; une prévision de stockage n'est plus émise "
               "après le jeudi 14:00 UTC du rapport.",
               "", "Cette issue se ferme seule au prochain contrôle sans anomalie."]
    return "\n".join(lignes)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="boucle.controle")
    ap.add_argument("--runs", required=True, help="JSON de l'API GitHub (runs du workflow de la boucle)")
    ap.add_argument("--rapport", default="rapport.md")
    ap.add_argument("--jour", help="date UTC forcée (tests uniquement)")
    args = ap.parse_args(argv)
    j = date.fromisoformat(args.jour) if args.jour else datetime.now(timezone.utc).date()
    runs = json.loads(Path(args.runs).read_text(encoding="utf-8"))
    problemes = controler(RACINE, runs, j)
    if problemes:
        Path(args.rapport).write_text(rapport(problemes, j), encoding="utf-8")
        print(rapport(problemes, j))
        return 1
    print(f"contrôle du {j} : OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
