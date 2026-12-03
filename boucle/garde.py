"""Garde-fou : une prévision publiée ne se modifie ni ne se supprime, ne peut pas être antidatée
par rapport à sa cible, et arrive avec sa preuve OpenTimestamps (.ots). Seul un .ots peut être
modifié, quand `ots upgrade` y ajoute l'attestation Bitcoin."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pandas as pd

from .registre import CIBLES

ZERO = "0" * 40


def _git(racine: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=racine, capture_output=True, text=True, check=True).stdout


def verifier(racine: Path, base: str | None, exiger_ots: bool = True) -> list[str]:
    erreurs: list[str] = []
    if base and base != ZERO:
        diff = _git(racine, "diff", "--name-status", "--no-renames", f"{base}", "HEAD", "--", "previsions/")
        ajoutes = []
        for ligne in diff.splitlines():
            statut, chemin = ligne.split("\t", 1)
            if statut == "M" and chemin.endswith(".ots"):
                continue  # `ots upgrade` complète la preuve, l'engagement sur le .json ne change pas
            if statut != "A":
                erreurs.append(f"{chemin} : statut {statut}, seuls les ajouts sont permis dans previsions/")
            else:
                ajoutes.append(Path(racine) / chemin)
    else:
        ajoutes = list((Path(racine) / "previsions").rglob("*.json"))
    for f in ajoutes:
        if f.suffix != ".json":
            continue
        if exiger_ots and not f.with_name(f.name + ".ots").exists():
            erreurs.append(f"{f.name} : pas de preuve OpenTimestamps (.ots)")
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            mod = CIBLES[p["cible"]]
            emise = pd.Timestamp(p["emise_le_utc"])
            if not mod.emission_valide(emise, p):
                erreurs.append(f"{f.name} : émise après la limite pour sa cible")
            if f.parent.name != p["cible"]:
                erreurs.append(f"{f.name} : rangée dans le mauvais dossier")
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"{f.name} : illisible ({e})")
    return erreurs + verifier_indice(racine, base, exiger_ots)


def verifier_indice(racine: Path, base: str | None, exiger_ots: bool = True) -> list[str]:
    """indice/ : même règle d'ajout seul ; chaque point arrive avec sa preuve et porte son millésime."""
    erreurs: list[str] = []
    ajoutes = []
    if base and base != ZERO:
        diff = _git(racine, "diff", "--name-status", "--no-renames", f"{base}", "HEAD", "--", "indice/")
        for ligne in diff.splitlines():
            statut, chemin = ligne.split("\t", 1)
            if not chemin.endswith((".json", ".ots")) or (statut == "M" and chemin.endswith(".ots")):
                continue  # la méthodologie évolue par versions datées ; les points, eux, sont figés
            if statut != "A":
                erreurs.append(f"{chemin} : statut {statut}, seuls les ajouts sont permis dans indice/")
            elif chemin.endswith(".json"):
                ajoutes.append(Path(racine) / chemin)
    else:
        ajoutes = list((Path(racine) / "indice").rglob("*.json"))
    for f in ajoutes:
        if exiger_ots and not f.with_name(f.name + ".ots").exists():
            erreurs.append(f"{f.name} : pas de preuve OpenTimestamps (.ots)")
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            if f.stem != p["millesime_steo"] or f.parent.name != p["indice"]:
                erreurs.append(f"{f.name} : nom ou dossier incohérent avec son contenu")
        except Exception as e:  # noqa: BLE001
            erreurs.append(f"{f.name} : illisible ({e})")
    return erreurs
