"""Vitrine publique : une page HTML statique, régénérée par la CI, qui montre les prévisions
contre la réalité, le score du modèle contre le naïf et la preuve d'horodatage de chaque prévision.

    python -m boucle.vitrine --sortie _site

Bibliothèque standard uniquement. La page ne lit que `previsions/` et `scores/`, déjà publics :
aucun prix de bourse, rien du dépôt privé. Les fichiers .json et .ots sont copiés à côté de la
page pour que chacun puisse télécharger la prévision et sa preuve, et la vérifier lui-même.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import json
import math
import shutil
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import note as _note

RACINE = Path(__file__).resolve().parent.parent

NOTE_STOCKAGE = ("https://github.com/AElSama/gas-storage-optimal-switching/blob/main/"
                 "docs/storage_research_note.pdf")

# Marqueurs binaires du format .ots (opentimestamps-client, attestations)
TAG_BITCOIN = bytes.fromhex("0588960d73d71901")
TAG_EN_ATTENTE = bytes.fromhex("83dfe30d2ef90c8e")

CIBLES = {
    "hh_spot": {
        "titre": "Henry Hub spot à une semaine",
        "unite": "$/MMBtu",
        "fmt": "{:.2f}",
        "quoi": "Prix spot du gaz Henry Hub (EIA, série RNGWHHD) sept jours après l'émission. "
                "Émission chaque jeudi.",
        "naif": "marche aléatoire avec la volatilité historique sur 3 ans",
    },
    "stockage_l48": {
        "titre": "Variation hebdo du stock de gaz US",
        "unite": "Bcf",
        "fmt": "{:+.0f}",
        "quoi": "Injection ou soutirage de la semaine dans les stockages US Lower 48 (EIA), "
                "émise avant la publication du rapport du jeudi.",
        "naif": "moyenne des 5 dernières années pour la même semaine",
    },
}
SEUIL_CONCLURE = 30
# Doublon volontaire de registre.SEUIL_TROP_BEAU : la vitrine n'importe pas pandas.
SEUIL_TROP_BEAU = {"hh_spot": 0.25, "stockage_l48": 0.60}


@dataclass
class Prevision:
    cible: str
    fichier: str
    doc: dict
    sha256: str
    preuve: str  # "bitcoin", "en_attente", "absente"
    score: dict = field(default_factory=dict)

    @property
    def date_cible(self) -> date:
        return date.fromisoformat(self.doc.get("date_cible") or self.doc["semaine_cible"])

    @property
    def emise(self) -> datetime:
        return datetime.fromisoformat(self.doc["emise_le_utc"])

    def q(self, qui: str, tau: str) -> float:
        return float(self.doc[qui]["quantiles"][tau])

    @property
    def notee(self) -> bool:
        return self.score.get("statut") == "notee"

    @property
    def realise(self) -> float | None:
        return float(self.score["realise"]) if self.notee else None


def statut_preuve(ots: Path) -> str:
    if not ots.exists():
        return "absente"
    d = ots.read_bytes()
    if TAG_BITCOIN in d:
        return "bitcoin"
    return "en_attente" if TAG_EN_ATTENTE in d else "absente"


def charger(racine: Path) -> dict[str, list[Prevision]]:
    out: dict[str, list[Prevision]] = {}
    for cible in CIBLES:
        scores = {}
        f_sc = racine / "scores" / f"{cible}.csv"
        if f_sc.exists():
            with open(f_sc, encoding="utf-8", newline="") as fh:
                scores = {r["fichier"]: r for r in csv.DictReader(fh)}
        prevs = []
        for f in sorted((racine / "previsions" / cible).glob("*.json")):
            brut = f.read_bytes()
            prevs.append(Prevision(cible, f.name, json.loads(brut), hashlib.sha256(brut).hexdigest(),
                                   statut_preuve(f.with_name(f.name + ".ots")), scores.get(f.name, {})))
        out[cible] = sorted(prevs, key=lambda p: (p.date_cible, p.emise))
    return out


def stats(prevs: list[Prevision]) -> dict:
    n = [p for p in prevs if p.notee]
    s = {"notees": len(n), "en_attente": sum(p.score.get("statut", "en_attente") == "en_attente" for p in prevs),
         "total": len(prevs), "skill": None, "couv_modele": None, "couv_naif": None}
    if n:
        pm = sum(float(p.score["pinball_modele"]) for p in n)
        pn = sum(float(p.score["pinball_naif"]) for p in n)
        s["skill"] = 1 - pm / pn if pn else None
        s["couv_modele"] = sum(p.score["dans_80_modele"] == "True" for p in n) / len(n)
        s["couv_naif"] = sum(p.score["dans_80_naif"] == "True" for p in n) / len(n)
    return s


# ---------------------------------------------------------------- graphiques SVG

L, H = 720, 300
MG, MD, MH, MB = 56, 16, 16, 36  # marges gauche, droite, haut, bas
e = html.escape


def _graduations(lo: float, hi: float, n: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1
    brut = (hi - lo) / n
    puiss = 10 ** math.floor(math.log10(brut))
    pas = next(m * puiss for m in (1, 2, 2.5, 5, 10) if m * puiss >= brut)
    v = (lo // pas) * pas
    out = []
    while v <= hi + 1e-9:
        if v >= lo - 1e-9:
            out.append(round(v, 10))
        v += pas
    return out


def _axes(y0: float, y1: float, x0: date, x1: date, fmt_y) -> tuple[str, callable, callable]:
    def X(d: date) -> float:
        span = (x1 - x0).days or 1
        return MG + (d - x0).days / span * (L - MG - MD)

    def Y(v: float) -> float:
        return H - MB - (v - y0) / (y1 - y0) * (H - MH - MB)

    parts = []
    for t in _graduations(y0, y1):
        parts.append(f'<line class="grille" x1="{MG}" x2="{L - MD}" y1="{Y(t):.1f}" y2="{Y(t):.1f}"/>'
                     f'<text class="axe" x="{MG - 8}" y="{Y(t) + 4:.1f}" text-anchor="end">{e(fmt_y(t))}</text>')
    n = 4
    vus = set()
    for i in range(n + 1):
        d = x0 + timedelta(days=round((x1 - x0).days * i / n))
        if d in vus:
            continue
        vus.add(d)
        anc = "start" if i == 0 else "end" if i == n else "middle"
        parts.append(f'<text class="axe" x="{X(d):.1f}" y="{H - 12}" text-anchor="{anc}">{d.isoformat()}</text>')
    parts.append(f'<line class="base" x1="{MG}" x2="{L - MD}" y1="{H - MB}" y2="{H - MB}"/>')
    return "".join(parts), X, Y


def _domaine_x(dates: list[date]) -> tuple[date, date]:
    x0, x1 = min(dates), max(dates)
    marge = max(timedelta(days=7), (x1 - x0) * 0.05)
    return x0 - marge, x1 + marge


def svg_intervalles(cible: str, prevs: list[Prevision]) -> str:
    cfg = CIBLES[cible]
    fmt = cfg["fmt"]
    if not prevs:
        return '<p class="vide">Aucune prévision émise pour l\'instant.</p>'
    vals = [p.q(w, t) for p in prevs for w in ("modele", "naif") for t in ("0.05", "0.95")]
    vals += [p.realise for p in prevs if p.notee]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    x0, x1 = _domaine_x([p.date_cible for p in prevs])
    axes, X, Y = _axes(lo - pad, hi + pad, x0, x1, lambda v: fmt.format(v))
    pas = min((b.date_cible - a.date_cible).days for a, b in zip(prevs, prevs[1:])) if len(prevs) > 1 else 30
    larg = max(4.0, min(16.0, 0.45 * pas / max((x1 - x0).days, 1) * (L - MG - MD)))
    marks = []
    for p in prevs:
        x = X(p.date_cible)
        q = {t: p.q("modele", t) for t in ("0.05", "0.10", "0.25", "0.50", "0.75", "0.90", "0.95")}
        nb, nh = p.q("naif", "0.10"), p.q("naif", "0.90")
        info = (f"Cible {p.date_cible.isoformat()} · émise {p.emise:%Y-%m-%d %H:%M} UTC\n"
                f"Modèle : médiane {fmt.format(q['0.50'])}, 80 % [{fmt.format(q['0.10'])} ; {fmt.format(q['0.90'])}]\n"
                f"Naïf : 80 % [{fmt.format(nb)} ; {fmt.format(nh)}]\n"
                + (f"Réalisé : {fmt.format(p.realise)}" if p.notee else "Réalisé : en attente"))
        g = [f'<g class="marque"><title>{e(info)}</title>',
             f'<rect class="cible-survol" x="{x - larg:.1f}" y="{MH}" width="{2 * larg:.1f}" height="{H - MH - MB}"/>']
        for (a, b), cls in ((("0.05", "0.95"), "b90"), (("0.10", "0.90"), "b80"), (("0.25", "0.75"), "b50")):
            g.append(f'<rect class="{cls}" x="{x - larg / 2:.1f}" y="{Y(q[b]):.1f}" width="{larg:.1f}" '
                     f'height="{max(Y(q[a]) - Y(q[b]), 1):.1f}" rx="2"/>')
        g.append(f'<line class="mediane" x1="{x - larg / 2 - 2:.1f}" x2="{x + larg / 2 + 2:.1f}" '
                 f'y1="{Y(q["0.50"]):.1f}" y2="{Y(q["0.50"]):.1f}"/>')
        xn = x + larg / 2 + 5
        g.append(f'<line class="naif" x1="{xn:.1f}" x2="{xn:.1f}" y1="{Y(nh):.1f}" y2="{Y(nb):.1f}"/>'
                 f'<line class="naif" x1="{xn - 3:.1f}" x2="{xn + 3:.1f}" y1="{Y(nh):.1f}" y2="{Y(nh):.1f}"/>'
                 f'<line class="naif" x1="{xn - 3:.1f}" x2="{xn + 3:.1f}" y1="{Y(nb):.1f}" y2="{Y(nb):.1f}"/>')
        if p.notee:
            g.append(f'<circle class="realise" cx="{x:.1f}" cy="{Y(p.realise):.1f}" r="4.5"/>')
        g.append("</g>")
        marks.append("".join(g))
    titre = f"Prévisions {cfg['titre'].lower()} contre la réalité"
    return (f'<svg viewBox="0 0 {L} {H}" role="img" aria-label="{e(titre)}">{axes}{"".join(marks)}</svg>')


def svg_skill(cible: str, prevs: list[Prevision]) -> str:
    n = [p for p in prevs if p.notee]
    if not n:
        att = [p for p in prevs if not p.notee]
        quand = (f" La première échoit le {min(p.date_cible for p in att).isoformat()}." if att else "")
        return (f'<p class="vide">Le score apparaîtra dès la première prévision échue et notée.{e(quand)}</p>')
    pts, pm, pn = [], 0.0, 0.0
    for p in n:
        pm += float(p.score["pinball_modele"])
        pn += float(p.score["pinball_naif"])
        pts.append((p.date_cible, (1 - pm / pn) * 100 if pn else 0.0))
    ys = [v for _, v in pts] + [0.0]
    lo, hi = min(ys), max(ys)
    pad = max((hi - lo) * 0.15, 5)
    x0, x1 = _domaine_x([d for d, _ in pts])
    axes, X, Y = _axes(lo - pad, hi + pad, x0, x1, lambda v: f"{v:+.0f} %")
    zero = f'<line class="zero" x1="{MG}" x2="{L - MD}" y1="{Y(0):.1f}" y2="{Y(0):.1f}"/>'
    chemin = " ".join(f"{'M' if i == 0 else 'L'}{X(d):.1f},{Y(v):.1f}" for i, (d, v) in enumerate(pts))
    pts_svg = "".join(
        f'<g class="marque"><title>{e(f"{d.isoformat()} · skill cumulé {v:+.1f} % après {i + 1} prévision(s)")}</title>'
        f'<circle class="cible-survol" cx="{X(d):.1f}" cy="{Y(v):.1f}" r="10"/>'
        f'<circle class="pt-skill" cx="{X(d):.1f}" cy="{Y(v):.1f}" r="4"/></g>'
        for i, (d, v) in enumerate(pts))
    return (f'<svg viewBox="0 0 {L} {H}" role="img" aria-label="Skill cumulé du modèle contre le naïf">'
            f'{axes}{zero}<path class="ligne-skill" d="{chemin}"/>{pts_svg}'
            f'<text class="axe" x="{L - MD}" y="{Y(0) - 6:.1f}" text-anchor="end">0 = aussi bon que le naïf</text></svg>')


# ---------------------------------------------------------------- calibration

TAUX = ("0.05", "0.10", "0.25", "0.50", "0.75", "0.90", "0.95")
INTERVALLES = (("50 %", "0.25", "0.75", 0.50), ("80 %", "0.10", "0.90", 0.80), ("90 %", "0.05", "0.95", 0.90))


def horizon(p: Prevision) -> str:
    h = p.doc.get("horizon_jours_ouvres")
    return f"{h} j. ouvrés" if h is not None else "rapport suivant"


def _pinball(p: Prevision, qui: str) -> float:
    y = p.realise
    return sum(max(float(t) * (y - p.q(qui, t)), (float(t) - 1) * (y - p.q(qui, t))) for t in TAUX) / len(TAUX)


def _dans(p: Prevision, qui: str, bas: str, haut: str) -> bool:
    return p.q(qui, bas) <= p.realise <= p.q(qui, haut)


def plage_binomiale(n: int, p: float, niveau: float = 0.90) -> tuple[int, int]:
    """Nombre de réalisations dans l'intervalle compatible avec une couverture vraie p :
    [lo, hi] tel que P(X < lo) <= (1-niveau)/2 et P(X > hi) <= (1-niveau)/2, X ~ B(n, p)."""
    a = (1 - niveau) / 2
    pmf = [math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(n + 1)]
    cum, lo = 0.0, 0
    while lo < n and cum + pmf[lo] <= a:
        cum += pmf[lo]
        lo += 1
    cum, hi = 0.0, n
    while hi > 0 and cum + pmf[hi] <= a:
        cum += pmf[hi]
        hi -= 1
    return lo, hi


def calibration(prevs: list[Prevision]) -> list[dict]:
    """Une ligne par horizon, plus « tous horizons » s'il y en a plusieurs."""
    n = [p for p in prevs if p.notee]
    groupes: dict[str, list[Prevision]] = {}
    for p in n:
        groupes.setdefault(horizon(p), []).append(p)
    groupes = dict(sorted(groupes.items()))
    if len(groupes) > 1:
        groupes["tous horizons"] = n
    lignes = []
    for h, g in groupes.items():
        l = {"horizon": h, "n": len(g)}
        for qui in ("modele", "naif"):
            l[f"pinball_{qui}"] = sum(_pinball(p, qui) for p in g) / len(g)
            for nom, bas, haut, _ in INTERVALLES:
                l[f"couv{nom}_{qui}"] = sum(_dans(p, qui, bas, haut) for p in g) / len(g)
            l[f"sous_{qui}"] = {t: sum(p.realise <= p.q(qui, t) for p in g) / len(g) for t in TAUX}
        l["skill"] = 1 - l["pinball_modele"] / l["pinball_naif"] if l["pinball_naif"] else None
        lo, hi = plage_binomiale(len(g), 0.80)
        k = round(l["couv80 %_modele"] * len(g))
        l["plage80"] = (lo, hi)
        l["verdict80"] = ("trop tôt pour conclure" if len(g) < SEUIL_CONCLURE
                          else "intervalles trop étroits" if k < lo
                          else "intervalles trop larges" if k > hi else "compatible avec 80 %")
        lignes.append(l)
    return lignes


def carte_calibration(cible: str, prevs: list[Prevision]) -> str:
    lignes = calibration(prevs)
    intro = ('<p class="discret">Couverture : part des réalisations tombées dans l\'intervalle central, à comparer '
             'au niveau visé. Perte quantile moyenne sur les 7 quantiles (≈ CRPS / 2, plus petit = mieux). '
             f'Aucune conclusion en deçà de {SEUIL_CONCLURE} prévisions notées par horizon.</p>')
    if not lignes:
        return (f'<div class="carte"><h3>Calibration par horizon</h3>{intro}'
                '<p class="vide">Trop tôt pour conclure : aucune prévision notée.</p></div>')
    fmt = "{:.3f}" if cible == "hh_spot" else "{:.1f}"
    corps = []
    for l in lignes:
        petit = l["n"] < SEUIL_CONCLURE
        couv = "".join(f'<td class="num">{_pct(l[f"couv{nom}_modele"])} <small>naïf {_pct(l[f"couv{nom}_naif"])}</small></td>'
                       for nom, *_ in INTERVALLES)
        lo, hi = l["plage80"]
        corps.append(
            f'<tr class="{"provisoire" if petit else ""}"><td>{e(l["horizon"])}</td><td class="num">{l["n"]}</td>{couv}'
            f'<td class="num">{fmt.format(l["pinball_modele"])} <small>naïf {fmt.format(l["pinball_naif"])}</small></td>'
            f'<td class="num">{_pct(l["skill"], True)}</td>'
            f'<td title="Plage binomiale à 90 % pour une couverture vraie de 80 % : {lo} à {hi} sur {l["n"]}">'
            f'{e(l["verdict80"])}</td></tr>')
    tete = ('<tr><th>Horizon</th><th>Notées</th>'
            + "".join(f"<th>Couverture {nom.replace(' ', '&nbsp;')}</th>" for nom, *_ in INTERVALLES)
            + "<th>Perte quantile</th><th>Skill</th><th>Verdict 80 %</th></tr>")
    tous = lignes[-1]
    fiab = ("<tr><th>Quantile visé</th>" + "".join(f'<th class="num">{float(t):.0%}</th>' for t in TAUX) + "</tr>"
            + "".join(f'<tr><td>{qui_txt}</td>' + "".join(f'<td class="num">{_pct(tous[f"sous_{qui}"][t])}</td>' for t in TAUX)
                      + "</tr>" for qui, qui_txt in (("modele", "Modèle"), ("naif", "Naïf"))))
    alerte = (f'<p class="note">Trop tôt pour conclure : {tous["n"]} prévision(s) notée(s) sur {SEUIL_CONCLURE}. '
              'Chiffres affichés à titre indicatif.</p>' if tous["n"] < SEUIL_CONCLURE else "")
    return (f'<div class="carte"><h3>Calibration par horizon</h3>{intro}{alerte}'
            f'<div class="defile"><table><thead>{tete}</thead><tbody>{"".join(corps)}</tbody></table></div>'
            '<p class="discret" style="margin-top:16px">Fréquence observée des réalisations sous chaque quantile '
            '(calibration parfaite : égale au quantile visé).</p>'
            f'<div class="defile"><table><tbody>{fiab}</tbody></table></div></div>')


# ---------------------------------------------------------------- page

def _pct(v, signe=False) -> str:
    if v is None:
        return "n/d"
    return f"{v:+.1%}".replace(".", ",") if signe else f"{v:.0%}"


def tuiles(cible: str, s: dict) -> str:
    alerte = ""
    if s["notees"] < SEUIL_CONCLURE:
        alerte = (f'<p class="note">{s["notees"]} prévision(s) notée(s) sur {SEUIL_CONCLURE} minimum : '
                  f'échantillon insuffisant pour conclure, résultats affichés à titre indicatif.</p>')
    seuil = SEUIL_TROP_BEAU.get(cible, 0.25)
    if s["notees"] >= 10 and s["skill"] is not None and s["skill"] > seuil:
        alerte += (f'<p class="note alerte">Skill supérieur à {seuil:.0%} : résultat inhabituel, '
                   'sous vérification.</p>')
    t = [("Émises", str(s["total"])), ("Notées", str(s["notees"])), ("En attente", str(s["en_attente"])),
         ("Skill vs naïf", _pct(s["skill"], True)),
         ("Couverture 80 %", f'{_pct(s["couv_modele"])} <small>naïf {_pct(s["couv_naif"])}</small>')]
    return ('<div class="tuiles">' + "".join(f'<div class="tuile"><span>{a}</span><b>{b}</b></div>' for a, b in t)
            + "</div>" + alerte)


BADGES = {
    "bitcoin": '<span class="badge ok">✓ ancrée dans Bitcoin</span>',
    "en_attente": '<span class="badge att">◷ en attente du bloc</span>',
    "absente": '<span class="badge ko">✗ preuve absente</span>',
}


def tableau(cible: str, prevs: list[Prevision]) -> str:
    fmt = CIBLES[cible]["fmt"]
    lignes = []
    for p in sorted(prevs, key=lambda p: p.emise, reverse=True):
        if p.notee:
            dedans = p.score.get("dans_80_modele") == "True"
            res = (f'{fmt.format(p.realise)} <span class="{"ok" if dedans else "ko"}">'
                   f'{"✓ dans" if dedans else "✗ hors"} 80 %</span>')
        else:
            res = '<span class="discret">abandonnée</span>' if p.score.get("statut") == "abandonnee" \
                else '<span class="discret">en attente</span>'
        lien = f"previsions/{cible}/{p.fichier}"
        lignes.append(
            "<tr>"
            f'<td>{p.emise:%Y-%m-%d %H:%M}</td><td>{p.date_cible.isoformat()}</td>'
            f'<td class="num">{fmt.format(p.q("modele", "0.50"))}</td>'
            f'<td class="num">{fmt.format(p.q("modele", "0.10"))} à {fmt.format(p.q("modele", "0.90"))}</td>'
            f'<td class="num">{fmt.format(p.q("naif", "0.10"))} à {fmt.format(p.q("naif", "0.90"))}</td>'
            f"<td>{res}</td>"
            f'<td>{BADGES[p.preuve]}<br><a href="{e(lien)}" download>.json</a> · '
            f'<a href="{e(lien)}.ots" download>.ots</a> · '
            f'<code title="SHA-256 complet : {p.sha256}">{p.sha256[:12]}…</code></td>'
            "</tr>")
    if not lignes:
        return ""
    return ('<div class="defile"><table><thead><tr><th>Émise (UTC)</th><th>Cible</th><th>Médiane</th>'
            '<th>80 % modèle</th><th>80 % naïf</th><th>Réalisé</th><th>Preuve</th></tr></thead><tbody>'
            + "".join(lignes) + "</tbody></table></div>")


def section(cible: str, prevs: list[Prevision]) -> str:
    cfg = CIBLES[cible]
    s = stats(prevs)
    return f"""
<section id="{cible}">
  <h2>{e(cfg['titre'])} <small>({e(cfg['unite'])})</small></h2>
  <p class="discret">{e(cfg['quoi'])} Référence naïve : {e(cfg['naif'])}.</p>
  {tuiles(cible, s)}
  <div class="carte">
    <h3>Prévisions contre réalité</h3>
    <div class="legende">
      <span><i class="lg b50"></i>50 %</span><span><i class="lg b80"></i>80 %</span><span><i class="lg b90"></i>90 % (modèle)</span>
      <span><i class="lg naif"></i>80 % naïf</span><span><i class="lg realise"></i>réalisé (EIA)</span>
    </div>
    {svg_intervalles(cible, prevs)}
  </div>
  <div class="carte">
    <h3>Skill cumulé contre le naïf</h3>
    <p class="discret">1 − perte quantile du modèle / perte du naïf, cumulée depuis la première prévision. Au-dessus de 0, le modèle fait mieux.</p>
    {svg_skill(cible, prevs)}
  </div>
  {carte_calibration(cible, prevs)}
  {tableau(cible, prevs)}
</section>"""


CSS = """
:root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grille:#e7e7e7;--base:#c2c2c2;
--bord:rgba(11,11,11,.1);--s1:#257de0;--s2:#f47230;--ok:#006c10;--ko:#dc3c3d;--att:#9a6a00;--lien:#1b64be}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0b0b0b;--surface:#191919;
--ink:#efefef;--ink2:#9c9c9c;--grille:#303030;--base:#474747;--bord:rgba(255,255,255,.1);--s1:#338ced;--s2:#e76624;
--ok:#53c556;--ko:#eb6263;--att:#fbb315;--lien:#84b9f3}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;--grille:#303030;
--base:#474747;--bord:rgba(255,255,255,.1);--s1:#338ced;--s2:#e76624;--ok:#53c556;--ko:#eb6263;--att:#fbb315;--lien:#84b9f3}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 16px 64px}
h1{font-size:1.9rem;line-height:1.2;margin:0 0 8px}h2{margin:48px 0 4px;font-size:1.4rem}h2 small{color:var(--ink2);font-weight:400}
h3{margin:0 0 8px;font-size:1rem}a{color:var(--lien)}
.discret,.axe{color:var(--ink2)}.chapo{font-size:1.1rem;max-width:720px}
.preuves{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px;margin:24px 0}
.preuves div,.carte,.tuile{background:var(--surface);border:1px solid var(--bord);border-radius:10px}
.preuves div{padding:14px 16px}.preuves b{display:block;margin-bottom:4px}
.carte{padding:16px;margin:16px 0}
.tuiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin:16px 0 8px}
.tuile{padding:10px 14px}.tuile span{display:block;color:var(--ink2);font-size:.85rem}.tuile b{font-size:1.35rem}
.tuile small{font-size:.8rem;color:var(--ink2);font-weight:400}
.note{font-size:.9rem;color:var(--ink2);margin:4px 0}.alerte{color:var(--ko)}
svg{width:100%;height:auto;display:block;font-size:12px}
@media (max-width:600px){svg{font-size:22px}}
svg .axe{fill:var(--ink2);font-variant-numeric:tabular-nums}.grille{stroke:var(--grille);stroke-width:1}
.base{stroke:var(--base)}.zero{stroke:var(--base);stroke-dasharray:4 4}
.b90{fill:var(--s1);opacity:.18}.b80{fill:var(--s1);opacity:.35}.b50{fill:var(--s1);opacity:.7}
.mediane{stroke:var(--ink);stroke-width:2}.naif{stroke:var(--s2);stroke-width:2}
.realise{fill:var(--ink);stroke:var(--surface);stroke-width:2}
.ligne-skill{fill:none;stroke:var(--s1);stroke-width:2}.pt-skill{fill:var(--s1);stroke:var(--surface);stroke-width:2}
.cible-survol{fill:transparent}.marque:hover .cible-survol{fill:var(--grille);opacity:.5}
.legende{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:.85rem;color:var(--ink2);margin-bottom:8px}
.lg{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.lg.b50{background:var(--s1);opacity:.7}.lg.b80{background:var(--s1);opacity:.35}.lg.b90{background:var(--s1);opacity:.18}
.lg.naif{width:3px;background:var(--s2)}.lg.realise{border-radius:50%;background:var(--ink)}
.vide{color:var(--ink2);padding:24px 8px;text-align:center}
.provisoire td{color:var(--ink2)}td small{color:var(--ink2)}
.defile{overflow-x:auto;margin-top:16px}
table{border-collapse:collapse;width:100%;font-size:.88rem;background:var(--surface)}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--grille);vertical-align:top}
th{color:var(--ink2);font-weight:600}.num{font-variant-numeric:tabular-nums;white-space:nowrap}
td{white-space:nowrap}code{font-size:.8rem}
.ok{color:var(--ok)}.ko{color:var(--ko)}.badge{font-size:.8rem;font-weight:600}.badge.att{color:var(--att)}
ol li{margin:6px 0}footer{margin-top:56px;color:var(--ink2);font-size:.85rem;border-top:1px solid var(--grille);padding-top:16px}
"""


def _md_html(texte: str) -> str:
    """Markdown minimal des notes générées : titres #/##, puces, paragraphes."""
    out, liste = [], False
    for l in texte.splitlines():
        if l.startswith("- "):
            if not liste:
                out.append("<ul>")
                liste = True
            out.append(f"<li>{e(l[2:])}</li>")
            continue
        if liste:
            out.append("</ul>")
            liste = False
        if l.startswith("## "):
            out.append(f"<h3>{e(l[3:])}</h3>")
        elif l.startswith("# "):
            continue  # le titre est porté par la section
        elif l.strip():
            out.append(f'<p class="discret">{e(l)}</p>')
    if liste:
        out.append("</ul>")
    return "".join(out)


def section_note(racine: Path) -> str:
    f = _note.derniere(racine)
    if f is None:
        return ""
    archives = sorted((racine / _note.DOSSIER).glob("*_note_hebdo.md"), reverse=True)
    liens = " · ".join(f'<a href="notes/hebdo/{e(a.name)}">{e(a.name[:10])}</a>' for a in archives[:12])
    return f"""
<section id="note">
<h2>Note hebdomadaire <small>({e(f.name[:10])})</small></h2>
<div class="carte">{_md_html(f.read_text(encoding="utf-8"))}</div>
<p class="discret">Archives : {liens}</p>
</section>"""


def page(donnees: dict[str, list[Prevision]], maintenant: datetime, racine: Path | None = None) -> str:
    toutes = [p for v in donnees.values() for p in v]
    n_btc = sum(p.preuve == "bitcoin" for p in toutes)
    derniere = max((p.emise for p in toutes), default=None)
    sections = "".join(section(c, donnees[c]) for c in CIBLES)
    derniere_txt = f"{derniere:%Y-%m-%d %H:%M} UTC" if derniere else "aucune"
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prévisions publiques du desk</title>
<meta name="description" content="Prévisions gaz (Henry Hub, stockage US) publiées avant les faits, horodatées dans Bitcoin et notées contre un modèle naïf.">
<style>{CSS}</style></head>
<body><main>
<p class="discret">Desk énergie · prévisions publiques</p>
<h1>Prévisions publiques horodatées et notées</h1>
<p class="chapo">Prévisions probabilistes sur le gaz naturel américain (prix spot Henry Hub, variation hebdomadaire
des stocks), émises automatiquement, horodatées dans la blockchain Bitcoin avant la date cible, puis évaluées
contre les valeurs publiées par l'EIA et contre une référence naïve. L'ensemble des prévisions est conservé,
quel que soit le résultat.</p>
<div class="preuves">
  <div><b>Datées avant les faits</b>Chaque prévision dispose d'une preuve OpenTimestamps : un bloc Bitcoin atteste son existence avant la date cible. {n_btc} sur {len(toutes)} ancrées à ce jour.</div>
  <div><b>Jamais modifiées</b>Une prévision publiée n'est jamais modifiée : toute altération, même d'un octet, invalide la preuve. L'intégration continue rejette toute modification.</div>
  <div><b>Notées contre un naïf</b>Évaluation par perte quantile (pinball) contre une référence simple, émise au même instant. Un modèle n'a de valeur que s'il fait mieux que cette référence.</div>
</div>
<p class="discret">Mise à jour le {maintenant:%Y-%m-%d %H:%M} UTC · dernière prévision émise : {derniere_txt}.
<a href="#verifier">Procédure de vérification</a> ·
<a href="stockage/">Démo : valorisation d'un stockage de gaz</a></p>
{section_note(racine) if racine else ""}
{sections}
<section id="verifier">
<h2>Procédure de vérification</h2>
<p>La vérification ne repose ni sur l'auteur ni sur GitHub. Pour toute ligne des tableaux :</p>
<ol>
<li>Télécharger le fichier <b>.json</b> (la prévision) et le fichier <b>.ots</b> (sa preuve).</li>
<li>Sur <a href="https://opentimestamps.org" rel="noopener">opentimestamps.org</a>, onglet « Stamp &amp; Verify », déposer les deux fichiers.</li>
<li>Le site indique le bloc Bitcoin et sa date. Une date antérieure à la date cible établit que la prévision n'a pas été rédigée a posteriori.</li>
<li>Facultatif : comparer l'empreinte SHA-256 du .json (<code>sha256sum fichier.json</code>) à celle du tableau. En ligne de commande : <code>pip install opentimestamps-client</code> puis <code>ots verify fichier.json.ots</code> (nœud Bitcoin local requis).</li>
</ol>
<p class="discret">« En attente du bloc » : la preuve est déposée auprès des calendriers OpenTimestamps et sera complétée
avec le bloc Bitcoin lors de l'exécution automatique suivante (quelques heures). Elle est déjà vérifiable sur le site.</p>
</section>
<section id="recherche">
<h2>Recherche : valorisation d'un stockage de gaz</h2>
<p>Note de recherche (anglais, 4 pages) : un cycle de stockage valorisé sur la prévision Henry Hub de l'EIA (STEO, domaine public) par switching optimal (LSMC bivarié découplé), validé contre des cas à solution connue, avec séparation intrinsèque / extrinsèque, deltas par mois, backtest de couverture et limites. <a href="{NOTE_STOCKAGE}">Lire la note (PDF)</a> · <a href="https://github.com/AElSama/gas-storage-optimal-switching">code et tests</a>.</p>
</section>
<section id="methode">
<h2>Méthodologie</h2>
<ul>
<li><b>Henry Hub</b> : médiane égale au dernier prix (aucune hypothèse directionnelle), incertitude estimée par volatilité EWMA. L'objectif est une meilleure calibration du risque que la référence naïve.</li>
<li><b>Stockage US</b> : moyenne 5 ans corrigée de l'anomalie des 4 dernières semaines et, depuis décembre 2026, de l'écart des degrés-jours de la semaine cible (NOAA CPC, pondérés gaz pour le chauffage, population pour la climatisation) à ceux des 5 mêmes semaines passées. Seules les observations et prévisions météo publiées avant l'émission sont utilisées.</li>
<li><b>Score</b> : perte quantile moyenne sur 7 quantiles (5 % à 95 %), skill = 1 − perte modèle / perte naïf. Couverture 80 % : part des réalisations tombées dans l'intervalle 10 %–90 %, à comparer à 80 %.</li>
<li><b>Limites</b> : en backtest, le modèle Henry Hub ne devance que marginalement la référence naïve (+1,4 %) ; le modèle de stockage avec météo la devance nettement (+41 %, erreur absolue moyenne de 19 Bcf contre 30, couverture 80 % de 73 %, donc intervalles un peu étroits), mais reste loin des 5 à 7 Bcf d'erreur du consensus des analystes. Le backtest suit les vraies dates de publication de l'EIA, décalées les semaines de jour férié (correction du 3 décembre 2026 : -0,04 point de skill). Ce résultat n'a pas valeur de preuve, les modèles ayant été choisis avec connaissance du passé. Seules les prévisions horodatées ci-dessus font foi, et aucune conclusion n'est tirée en deçà de {SEUIL_CONCLURE} prévisions notées par cible.</li>
<li><b>Références</b> : <a href="https://github.com/AElSama/desk-energie/blob/main/REFERENCES.md" rel="noopener">bibliographie du desk</a>.</li>
</ul>
</section>
<footer>
Données réalisées : U.S. Energy Information Administration (EIA), domaine public. Degrés-jours : NOAA Climate Prediction Center, domaine public. Aucun prix de bourse sous licence n'est publié ici.
Analyse statistique, ne constituant pas un conseil en investissement ni une recommandation d'achat ou de vente.
Page générée automatiquement par GitHub Actions à partir des fichiers publiés.
</footer>
</main></body></html>
"""


def construire(racine: Path, sortie: Path, maintenant: datetime | None = None) -> Path:
    maintenant = maintenant or datetime.now(timezone.utc)
    donnees = charger(racine)
    if sortie.exists():
        shutil.rmtree(sortie)
    sortie.mkdir(parents=True)
    for cible, prevs in donnees.items():
        d = sortie / "previsions" / cible
        d.mkdir(parents=True, exist_ok=True)
        for p in prevs:
            src = racine / "previsions" / cible / p.fichier
            shutil.copy2(src, d / p.fichier)
            ots = src.with_name(src.name + ".ots")
            if ots.exists():
                shutil.copy2(ots, d / ots.name)
    d_notes = racine / _note.DOSSIER
    if d_notes.exists():
        shutil.copytree(d_notes, sortie / _note.DOSSIER)
    demo = racine / "vitrine" / "stockage"
    if demo.exists():  # démo statique de valorisation du stockage (HTML + JS, calcul dans le navigateur)
        (sortie / "stockage").mkdir()
        for nom in ("index.html", "moteur.js", "demo.js"):
            shutil.copy2(demo / nom, sortie / "stockage" / nom)
    from . import vitrine_indice  # page de l'indice de valeur du stockage, si la série existe
    indice = vitrine_indice.construire(racine, sortie, maintenant)
    html_index = page(donnees, maintenant, racine)
    if indice:
        html_index = html_index.replace("valorisation d'un stockage de gaz</a></p>",
                                        "valorisation d'un stockage de gaz</a> · "
                                        '<a href="indice-stockage.html">Indice de valeur du stockage</a></p>', 1)
    (sortie / "index.html").write_text(html_index, encoding="utf-8")
    (sortie / ".nojekyll").write_text("", encoding="utf-8")
    return sortie / "index.html"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="boucle.vitrine")
    ap.add_argument("--sortie", default="_site")
    args = ap.parse_args(argv)
    f = construire(RACINE, Path(args.sortie))
    print(f"vitrine : {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
