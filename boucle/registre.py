"""Écriture immuable des prévisions et calcul des scores."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

from . import VERSION_SCHEMA, hh, stockage
from .score import dans_intervalle, pinball

CIBLES = {hh.NOM: hh, stockage.NOM: stockage}
# Skill au-delà duquel on soupçonne une fuite : nettement au-dessus du backtest de chaque modèle
# (Henry Hub +1 %, stockage avec météo +41 %, voir boucle/README.md).
SEUIL_TROP_BEAU = {"hh_spot": 0.25, "stockage_l48": 0.60}
SOURCE = "U.S. Energy Information Administration (EIA), domaine public"


def commit_courant() -> str:
    if os.environ.get("GITHUB_SHA"):
        return os.environ["GITHUB_SHA"]
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except Exception:
        return "inconnu"


def chemin(racine: Path, prevision: dict, emise: pd.Timestamp) -> Path:
    if prevision["cible"] == hh.NOM:
        nom = f"{emise.date().isoformat()}.json"
    else:
        nom = f"semaine-{prevision['semaine_cible']}.json"
    return Path(racine) / "previsions" / prevision["cible"] / nom


def ecrire(racine: Path, prevision: dict, emise: pd.Timestamp, code_serie: str) -> Path | None:
    """Écrit la prévision si le fichier n'existe pas. Ne réécrit JAMAIS un fichier existant."""
    f = chemin(racine, prevision, emise)
    if f.exists():
        return None
    doc = {
        "schema": VERSION_SCHEMA,
        "emise_le_utc": emise.tz_convert("UTC").isoformat(timespec="seconds"),
        "code_commit": commit_courant(),
        "source": f"{SOURCE}, série {code_serie}",
        **prevision,
    }
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "x", encoding="utf-8") as fh:  # "x" : échoue si le fichier existe
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return f


def lire_toutes(racine: Path, cible: str) -> list[tuple[Path, dict]]:
    d = Path(racine) / "previsions" / cible
    return [(f, json.loads(f.read_text(encoding="utf-8"))) for f in sorted(d.glob("*.json"))]


def _q(d: dict) -> dict[float, float]:
    return {float(k): v for k, v in d["quantiles"].items()}


def noter(racine: Path, cible: str, serie: pd.Series, maintenant: pd.Timestamp) -> pd.DataFrame:
    mod = CIBLES[cible]
    lignes = []
    for f, p in lire_toutes(racine, cible):
        r = mod.realise(serie, p)
        base = {"fichier": f.name, "emise_le_utc": p["emise_le_utc"],
                "cible": p.get("date_cible") or p.get("semaine_cible")}
        if r is None:
            statut = "abandonnee" if maintenant.tz_localize(None) > mod.notable_apres(p) else "en_attente"
            lignes.append({**base, "statut": statut})
            continue
        y, date_obs = r
        qm, qn = _q(p["modele"]), _q(p["naif"])
        lignes.append({**base, "statut": "notee", "date_observation": date_obs, "realise": y,
                       "mediane_modele": qm[0.5], "mediane_naif": qn[0.5],
                       "pinball_modele": round(pinball(qm, y), 5), "pinball_naif": round(pinball(qn, y), 5),
                       "dans_80_modele": dans_intervalle(qm, y), "dans_80_naif": dans_intervalle(qn, y),
                       **_challenger(p, y)})
    cols = ["fichier", "emise_le_utc", "cible", "statut", "date_observation", "realise",
            "mediane_modele", "mediane_naif", "pinball_modele", "pinball_naif", "dans_80_modele", "dans_80_naif",
            "modele_challenger", "mediane_challenger", "pinball_challenger", "dans_80_challenger"]
    return pd.DataFrame(lignes, columns=cols)


def _challenger(p: dict, y: float) -> dict:
    """Score du challenger publié à côté du modèle (période d'essai), s'il y en a un."""
    if "challenger" not in p:
        return {}
    qc = _q(p["challenger"])
    return {"modele_challenger": p["challenger"]["nom"], "mediane_challenger": qc[0.5],
            "pinball_challenger": round(pinball(qc, y), 5), "dans_80_challenger": dans_intervalle(qc, y)}


def resume(scores: dict[str, pd.DataFrame], maintenant: pd.Timestamp) -> str:
    out = ["# Scores des prévisions publiques", "",
           f"Mis à jour le {maintenant.strftime('%Y-%m-%d %H:%M')} UTC, recalculé à chaque run à partir de",
           "`previsions/` et des données EIA publiées. Skill = 1 - perte du modèle / perte du naïf",
           "(perte quantile moyenne, plus petit = mieux). Skill > 0 : le modèle bat le naïf.", "",
           "| Cible | Notées | En attente | Skill (pinball) | Couverture 80 % modèle | Couverture 80 % naïf |",
           "|---|---|---|---|---|---|"]
    alertes, essais = [], []
    for cible, df in scores.items():
        n = df[df["statut"] == "notee"]
        att = int((df["statut"] == "en_attente").sum())
        if len(n):
            sk = 1 - n["pinball_modele"].mean() / n["pinball_naif"].mean()
            cm, cn = n["dans_80_modele"].mean(), n["dans_80_naif"].mean()
            out.append(f"| {cible} | {len(n)} | {att} | {sk:+.1%} | {cm:.0%} | {cn:.0%} |")
            if len(n) < 30:
                alertes.append(f"- {cible} : {len(n)} prévisions notées, trop peu pour conclure (viser 30 au moins).")
            if len(n) >= 10 and sk > SEUIL_TROP_BEAU.get(cible, 0.25):
                alertes.append(f"- {cible} : skill de {sk:.0%}, trop beau. Chercher une fuite d'information avant d'y croire.")
            if len(n) >= 20 and not 0.65 <= cm <= 0.92:
                alertes.append(f"- {cible} : couverture 80 % du modèle à {cm:.0%}, intervalles mal calibrés.")
        else:
            out.append(f"| {cible} | 0 | {att} | n/d | n/d | n/d |")
        c = n[n["pinball_challenger"].notna()] if len(n) else n
        if len(c):
            sk_c = 1 - c["pinball_challenger"].astype(float).mean() / c["pinball_naif"].mean()
            sk_m = 1 - c["pinball_modele"].mean() / c["pinball_naif"].mean()
            essais.append(f"| {cible} | {c['modele_challenger'].iloc[-1]} | {len(c)} | {sk_c:+.1%} | {sk_m:+.1%} | "
                          f"{c['dans_80_challenger'].astype(bool).mean():.0%} |")
    if essais:
        out += ["", "## Modèles en période d'essai", "",
                "Publiés dans les mêmes fichiers que le modèle, au même instant, sans le remplacer. Comparés sur les",
                "mêmes semaines. Un challenger ne remplace le modèle qu'après 30 prévisions notées au moins.", "",
                "| Cible | Challenger | Notées | Skill challenger | Skill modèle (mêmes semaines) | Couverture 80 % challenger |",
                "|---|---|---|---|---|---|", *essais]
    if alertes:
        out += ["", "## Alertes", "", *alertes]
    out += ["", f"Source des réalisations : {SOURCE}.", ""]
    return "\n".join(out)
