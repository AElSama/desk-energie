#!/usr/bin/env python3
"""Garde-fou du desk : bloque les secrets et, dans le dépôt public, les prix bruts.

Deux règles du desk, appliquées par le code plutôt que par la mémoire :
  - jamais de jeton ni de mot de passe dans un fichier versionné (dépôts public ET privé) ;
  - jamais de prix bruts d'une bourse (EEX, EPEX, ICE, CME) dans le dépôt public.

Usage :
  python outils/garde_fou.py --mode public            # tous les fichiers suivis par git (CI)
  python outils/garde_fou.py --mode public --staged   # fichiers indexés (hook pre-commit)
  python outils/garde_fou.py --mode prive FICHIER...  # fichiers donnés

Faux positif sur une ligne précise : ajoute le commentaire `garde-fou: ok` sur la ligne.
Code de sortie 1 si au moins un problème, 0 sinon. Bibliothèque standard uniquement.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import subprocess
import sys
from pathlib import Path

MARQUEUR_OK = "garde-fou: ok"

# Formats de jetons connus : on les bloque quel que soit le contexte.
MOTIFS_JETONS = [
    ("jeton GitHub", re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("jeton GitHub", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b")),
    ("clé AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("clé Anthropic", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}\b")),
    ("clé OpenAI", re.compile(r"\bsk-(proj-)?[A-Za-z0-9]{32,}\b")),
    ("clé Slack", re.compile(r"\bxox[abpors]-[A-Za-z0-9-]{10,}\b")),
    ("clé privée", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

# Affectation d'une valeur littérale à un nom qui ressemble à un secret :
#   NOM_DU_JETON = "<valeur littérale>"  (exemples dans tests/)
NOMS_SECRETS = r"(token|jeton|api[_-]?key|apikey|secret|password|passwd|mot[_-]?de[_-]?passe|cle[_-]?api)"
MOTIF_AFFECTATION = re.compile(
    rf"""(?ix)
    \b[\w.-]*{NOMS_SECRETS}[\w.-]*\b   # nom de variable
    \s*[:=]\s*                          # = ou :
    (?P<q>['"]?)(?P<valeur>[^\s'"#,;)]{{8,}})(?P=q)
    """
)
# Valeurs qui ne sont pas des secrets : lecture d'environnement, gabarits, exemples.
VALEURS_INOFFENSIVES = re.compile(
    r"(?i)^(os\.environ|os\.getenv|getenv|environ|\$\{|\$\{\{|secrets\.|env\.|<|xxx|changeme|none|null|true|false|"
    r"votre|ton_|your_|example|exemple|placeholder|required|optional|str\b|string\b)"
)

# Fichiers qui ne doivent jamais être versionnés, quel que soit le dépôt.
FICHIERS_INTERDITS_PARTOUT = [
    re.compile(r"(^|/)\.env(\.[^/]*)?$"),
    re.compile(r"\.(pem|key|p12|pfx)$"),
    re.compile(r"(^|/)secrets/"),
]
EXCEPTIONS_FICHIERS = [re.compile(r"(^|/)\.env\.example$")]

# Dépôt public : fichiers de prix bruts.
FICHIERS_BRUTS = [
    re.compile(r"(^|/)donnees/brutes/"),
    re.compile(r"(^|/)prix/"),
    re.compile(r"_brut\.(csv|parquet|xlsx|json)$"),
]
BOURSES = {"eex", "epex", "epex spot", "ice", "ice endex", "cme", "nymex", "powernext"}
COLONNES_BRUTES = re.compile(r"(?i)^(prix_reglement|settlement|settle|prix_brut|close|cloture)(_|$)")

EXTENSIONS_TEXTE = {
    ".py", ".md", ".txt", ".csv", ".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".sh",
    ".ipynb", ".r", ".sql", ".env", ".example", "",
}


def fichiers_suivis(staged: bool) -> list[str]:
    if staged:
        cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    else:
        cmd = ["git", "ls-files"]
    sortie = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    return [ligne for ligne in sortie.splitlines() if ligne.strip()]


def lire(chemin: str, staged: bool) -> str | None:
    """Contenu du fichier (version indexée si --staged), ou None s'il est binaire."""
    try:
        if staged:
            brut = subprocess.run(["git", "show", f":{chemin}"], capture_output=True, check=True).stdout
        else:
            brut = Path(chemin).read_bytes()
    except (OSError, subprocess.CalledProcessError):
        return None
    if b"\x00" in brut[:8000]:
        return None
    return brut.decode("utf-8", errors="replace")


def verifier_secrets(chemin: str, texte: str) -> list[str]:
    problemes = []
    for num, ligne in enumerate(texte.splitlines(), 1):
        if MARQUEUR_OK in ligne:
            continue
        for nom, motif in MOTIFS_JETONS:
            if motif.search(ligne):
                problemes.append(f"{chemin}:{num}: {nom} probable")
        for m in MOTIF_AFFECTATION.finditer(ligne):
            valeur = m.group("valeur")
            if VALEURS_INOFFENSIVES.match(valeur):
                continue
            # Une valeur qui ressemble à un identifiant de code (appel, attribut) n'est pas un secret.
            if re.fullmatch(r"[A-Za-z_][\w.]*\(.*", valeur) or re.fullmatch(r"[a-z_]+(\.[a-z_]+)+", valeur):
                continue
            # Un secret mélange en général lettres et chiffres.
            if not (re.search(r"[A-Za-z]", valeur) and re.search(r"\d", valeur)):
                continue
            problemes.append(f"{chemin}:{num}: valeur littérale affectée à « {m.group(0).split('=')[0].split(':')[0].strip()} »")
    return problemes


def verifier_csv_brut(chemin: str, texte: str) -> list[str]:
    """Un CSV public ne doit pas porter de prix de règlement ni de prix sourcés d'une bourse."""
    try:
        lecteur = csv.DictReader(io.StringIO(texte))
        colonnes = [c.strip() for c in (lecteur.fieldnames or [])]
        problemes = []
        brutes = [c for c in colonnes if COLONNES_BRUTES.match(c)]
        if brutes:
            problemes.append(f"{chemin}: colonne(s) de prix brut {brutes} interdite(s) dans le dépôt public")
        if "source" in colonnes and any(c.startswith("prix") for c in colonnes):
            for i, ligne in enumerate(lecteur, 2):
                if (ligne.get("source") or "").strip().lower() in BOURSES:
                    problemes.append(
                        f"{chemin}:{i}: prix sourcé de {ligne['source']} : publie un calcul dérivé, pas le prix brut"
                    )
                    break
                if i > 5000:
                    break
        return problemes
    except csv.Error:
        return []


def verifier(chemins: list[str], mode: str, staged: bool) -> list[str]:
    problemes: list[str] = []
    for chemin in chemins:
        norme = chemin.replace("\\", "/")
        if not any(e.search(norme) for e in EXCEPTIONS_FICHIERS):
            if any(m.search(norme) for m in FICHIERS_INTERDITS_PARTOUT):
                problemes.append(f"{chemin}: fichier de secrets, à retirer de git (et à mettre dans .gitignore)")
                continue
        if mode == "public" and any(m.search(norme) for m in FICHIERS_BRUTS):
            problemes.append(f"{chemin}: données brutes interdites dans le dépôt public (place-les dans desk-prive)")
            continue
        if Path(norme).suffix.lower() not in EXTENSIONS_TEXTE and not norme.endswith(".env.example"):
            continue
        texte = lire(chemin, staged)
        if texte is None:
            continue
        problemes += verifier_secrets(chemin, texte)
        if mode == "public" and norme.lower().endswith(".csv"):
            problemes += verifier_csv_brut(chemin, texte)
    return problemes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mode", choices=["public", "prive"], default="public")
    p.add_argument("--staged", action="store_true", help="vérifie les fichiers indexés (hook pre-commit)")
    p.add_argument("chemins", nargs="*", help="fichiers à vérifier (défaut : fichiers suivis par git)")
    args = p.parse_args(argv)

    chemins = args.chemins or fichiers_suivis(args.staged)
    problemes = verifier(chemins, args.mode, args.staged and not args.chemins)
    if problemes:
        print(f"Garde-fou ({args.mode}) : {len(problemes)} problème(s)", file=sys.stderr)
        for pb in problemes:
            print(f"  - {pb}", file=sys.stderr)
        print(
            "Rien n'est envoyé. Secrets : variables d'environnement ou secrets GitHub. "
            "Faux positif : ajoute « garde-fou: ok » sur la ligne.",
            file=sys.stderr,
        )
        return 1
    print(f"Garde-fou ({args.mode}) : {len(chemins)} fichier(s) vérifié(s), rien à signaler.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
