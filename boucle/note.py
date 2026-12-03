"""Note publique hebdomadaire, générée sans intervention à partir de `previsions/` et `scores/`.

Un fichier par semaine, `notes/hebdo/<date>_note_hebdo.md`, écrit en mode « x » : jamais réécrit
(même règle que les prévisions). Ton de note de méthodologie : constats chiffrés, pas d'opinion
de marché, aucune recommandation. Aucun prix de bourse sous licence : seules les données EIA et
NOAA (domaine public) et les prévisions déjà publiées sont citées.
"""
from __future__ import annotations

import csv
import json
from datetime import date, datetime, timedelta
from pathlib import Path

DOSSIER = Path("notes") / "hebdo"
SEUIL_CONCLURE = 30
JOURS_EMISSION = (4, 0)  # vendredi, lundi en rattrapage
TITRES = {"hh_spot": ("Henry Hub spot à une semaine", "$/MMBtu", "{:.2f}"),
          "stockage_l48": ("Variation hebdo du stock de gaz US", "Bcf", "{:+.0f}")}


def _scores(racine: Path, cible: str) -> list[dict]:
    f = racine / "scores" / f"{cible}.csv"
    if not f.exists():
        return []
    with open(f, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _prevs(racine: Path, cible: str) -> dict[str, dict]:
    d = racine / "previsions" / cible
    return {f.name: json.loads(f.read_text(encoding="utf-8")) for f in sorted(d.glob("*.json"))} if d.exists() else {}


def _pct(v: float, signe: bool = False) -> str:
    return (f"{v:+.1%}" if signe else f"{v:.0%}").replace(".", ",")


def _bloc(racine: Path, cible: str, jour: date) -> list[str]:
    titre, unite, fmt = TITRES[cible]
    sc, prevs = _scores(racine, cible), _prevs(racine, cible)
    notees = [r for r in sc if r.get("statut") == "notee"]
    debut = jour - timedelta(days=7)
    # date de publication de la réalisation : le rapport stockage sort 6 jours après la fin de semaine
    delai = timedelta(days=6 if cible == "stockage_l48" else 0)
    recentes = [r for r in notees if r.get("date_observation")
                and debut < date.fromisoformat(r["date_observation"]) + delai <= jour]
    out = [f"## {titre} ({unite})", ""]
    if recentes:
        for r in recentes:
            y, mm, mn = float(r["realise"]), float(r["mediane_modele"]), float(r["mediane_naif"])
            dedans = "dans" if r["dans_80_modele"] == "True" else "hors de"
            meilleur = "modèle" if float(r["pinball_modele"]) < float(r["pinball_naif"]) else "naïf"
            out.append(f"- Cible {r['cible']} : réalisé {fmt.format(y)}, médiane modèle {fmt.format(mm)}, "
                       f"naïf {fmt.format(mn)}. Réalisé {dedans} l'intervalle 80 % du modèle ; "
                       f"perte quantile la plus faible : {meilleur}.")
    else:
        out.append("- Aucune prévision arrivée à échéance cette semaine.")
    if notees:
        pm = sum(float(r["pinball_modele"]) for r in notees)
        pn = sum(float(r["pinball_naif"]) for r in notees)
        cm = sum(r["dans_80_modele"] == "True" for r in notees) / len(notees)
        out.append(f"- Cumul : {len(notees)} prévision(s) notée(s), skill {_pct(1 - pm / pn, True)} contre le naïf, "
                   f"couverture 80 % {_pct(cm)} (cible 80 %).")
        if len(notees) < SEUIL_CONCLURE:
            out.append(f"- Échantillon inférieur à {SEUIL_CONCLURE} : aucune conclusion statistique à ce stade.")
    en_cours = [(n, p) for n, p in prevs.items()
                if date.fromisoformat(p.get("date_cible") or p["semaine_cible"]) > jour - timedelta(days=1)]
    for n, p in en_cours[-1:]:
        q = p["modele"]["quantiles"]
        c = p.get("date_cible") or p["semaine_cible"]
        ligne = (f"- Prévision en cours (cible {c}) : médiane {fmt.format(q['0.50'])}, intervalle 80 % "
                 f"{fmt.format(q['0.10'])} à {fmt.format(q['0.90'])} ({p['modele']['nom']}).")
        par = p["modele"].get("parametres", {})
        if "ecart_hdd" in par:
            ligne += (f" Degrés-jours de la semaine cible contre les 5 mêmes semaines passées : "
                      f"{par['ecart_hdd']:+.0f} HDD, {par['ecart_cdd']:+.0f} CDD "
                      f"({par['jours_meteo_prevus']} jour(s) sur 7 issus de prévisions NOAA).")
        out.append(ligne)
    return out + [""]


def rediger(racine: Path, jour: date) -> str:
    lignes = [f"# Note hebdomadaire du {jour.isoformat()}", "",
              "Note générée automatiquement à partir des prévisions publiées et de leurs scores. "
              "Constats statistiques uniquement.", ""]
    for cible in TITRES:
        lignes += _bloc(racine, cible, jour)
    lignes += ["Sources : U.S. Energy Information Administration (EIA) et NOAA Climate Prediction Center, "
               "domaine public. Analyse statistique, ne constituant pas un conseil en investissement ni "
               "une recommandation d'achat ou de vente.", ""]
    return "\n".join(lignes)


def ecrire(racine: Path, maintenant: datetime) -> Path | None:
    """Écrit la note du jour si c'est un jour d'émission et qu'aucune note n'a moins de 6 jours."""
    jour = maintenant.date()
    d = Path(racine) / DOSSIER
    if maintenant.weekday() not in JOURS_EMISSION:
        return None
    existantes = [date.fromisoformat(f.name[:10]) for f in d.glob("*_note_hebdo.md")] if d.exists() else []
    if any(0 <= (jour - x).days < 6 for x in existantes):
        return None
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{jour.isoformat()}_note_hebdo.md"
    with open(f, "x", encoding="utf-8") as fh:
        fh.write(rediger(Path(racine), jour))
    return f


def derniere(racine: Path) -> Path | None:
    d = Path(racine) / DOSSIER
    notes = sorted(d.glob("*_note_hebdo.md")) if d.exists() else []
    return notes[-1] if notes else None
