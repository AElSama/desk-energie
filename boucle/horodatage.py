"""Horodatage tiers des prévisions par OpenTimestamps (ancrage dans la blockchain Bitcoin).

- `horodater_nouvelles` : crée `x.json.ots` pour chaque prévision qui n'en a pas encore. Les
  serveurs de calendrier publics renvoient tout de suite une preuve « en attente ».
- `completer` : quelques heures plus tard, la transaction Bitcoin est minée ; `ots upgrade`
  ajoute au fichier .ots le chemin complet jusqu'à l'en-tête du bloc. La preuve devient alors
  vérifiable sans faire confiance à personne (ni GitHub, ni les calendriers, ni moi).

Le .ots ne s'engage que sur l'empreinte SHA-256 du .json : toucher un seul octet de la prévision
rend la preuve invalide.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ATTESTATION_BITCOIN = "BitcoinBlockHeaderAttestation"
DOSSIERS = ("previsions", "indice")  # tout fichier publié en ajout seul y reçoit sa preuve


def _ots(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["ots", *args], capture_output=True, text=True)


def a_horodater(racine: Path) -> list[Path]:
    return [f for d in DOSSIERS for f in sorted((Path(racine) / d).rglob("*.json"))
            if not f.with_name(f.name + ".ots").exists()]


def horodater_nouvelles(racine: Path) -> list[Path]:
    fichiers = a_horodater(racine)
    if not fichiers:
        return []
    r = _ots("stamp", *map(str, fichiers))
    manquants = [f for f in fichiers if not f.with_name(f.name + ".ots").exists()]
    if r.returncode != 0 or manquants:
        raise RuntimeError(f"OpenTimestamps a échoué : {r.stderr.strip()[-500:]}")
    return fichiers


def est_complet(ots: Path) -> bool:
    return ATTESTATION_BITCOIN in _ots("info", str(ots)).stdout


def completer(racine: Path) -> list[Path]:
    completes = []
    for ots in [o for d in DOSSIERS for o in sorted((Path(racine) / d).rglob("*.ots"))]:
        if est_complet(ots):
            continue
        _ots("upgrade", str(ots))  # code retour non nul tant que le bloc n'est pas miné : normal
        bak = ots.with_name(ots.name + ".bak")
        if bak.exists():
            bak.unlink()
        if est_complet(ots):
            completes.append(ots)
    return completes
