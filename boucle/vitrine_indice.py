"""Page publique de l'indice de valeur du stockage (indice-stockage.html), bibliothèque standard uniquement.

Lit `donnees/derivees/indice_stockage_hh.csv` (régénéré par `python -m boucle indice`) et les fichiers
`indice/stockage_hh/*.json` (copiés à côté de la page avec leurs preuves .ots). Aucun prix de bourse.
"""
from __future__ import annotations

import csv
import shutil
from datetime import date, datetime
from pathlib import Path

from .vitrine import CSS, H, L, MB, MD, MG, MH, _axes, _domaine_x, e, statut_preuve

CSV = Path("donnees") / "derivees" / "indice_stockage_hh.csv"
DOSSIER = Path("indice") / "stockage_hh"
DEPOT = "https://github.com/AElSama/desk-energie"
BADGES = {"bitcoin": "ancré dans Bitcoin", "en_attente": "en attente du bloc", "absente": "—"}

CSS_INDICE = """
.a-intr{fill:var(--s1);opacity:.55}.a-extr{fill:var(--s2);opacity:.55}
.l-tot{fill:none;stroke:var(--ink);stroke-width:2}.p-courant{fill:var(--ink);stroke:var(--surface);stroke-width:2}
.lg.intr{background:var(--s1);opacity:.55}.lg.extr{background:var(--s2);opacity:.55}.lg.tot{height:2px;background:var(--ink)}
table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px;border-bottom:1px solid var(--bord);text-align:right}th:first-child,td:first-child{text-align:left}
.defile{overflow-x:auto}
"""


def lire(racine: Path) -> list[dict]:
    f = Path(racine) / CSV
    if not f.exists():
        return []
    with f.open(encoding="utf-8") as fh:
        return [r for r in csv.DictReader(fh) if r.get("total_usd_mmbtu")]


def _f(r: dict, c: str) -> float:
    return float(r[c])


def svg_serie(rows: list[dict]) -> str:
    pts = [(date.fromisoformat(r["millesime_steo"] + "-01"), _f(r, "intrinseque_usd_mmbtu"),
            max(_f(r, "extrinseque_usd_mmbtu"), 0.0), r) for r in rows]
    x0, x1 = _domaine_x([p[0] for p in pts])
    hi = max(i + x for _, i, x, _ in pts)
    axes, X, Y = _axes(0.0, hi * 1.08 or 1.0, x0, x1, lambda v: f"{v:.2f}")
    bas = " ".join(f"{X(d):.1f},{Y(0):.1f}" for d, *_ in reversed(pts))
    intr = " ".join(f"{X(d):.1f},{Y(i):.1f}" for d, i, _, _ in pts)
    tot = " ".join(f"{X(d):.1f},{Y(i + x):.1f}" for d, i, x, _ in pts)
    intr_rev = " ".join(f"{X(d):.1f},{Y(i):.1f}" for d, i, _, _ in reversed(pts))
    marques = []
    pas = (X(pts[1][0]) - X(pts[0][0])) if len(pts) > 1 else 20
    for d, i, x, r in pts:
        info = (f"STEO {r['millesime_steo']} (valorisé le {r['date_valorisation']}, cycle {r['cycle_debut']} → "
                f"{r['cycle_fin']})\nIntrinsèque {i:.3f} · extrinsèque {_f(r, 'extrinseque_usd_mmbtu'):.3f} · "
                f"total {_f(r, 'total_usd_mmbtu'):.3f} $/MMBtu\n"
                + ("Calculé le jour même" if r["mode"] == "courant" else "Reconstitué depuis les archives EIA"))
        point = (f'<circle class="p-courant" cx="{X(d):.1f}" cy="{Y(i + x):.1f}" r="4"/>'
                 if r["mode"] == "courant" else "")
        marques.append(f'<g class="marque"><title>{e(info)}</title><rect class="cible-survol" '
                       f'x="{X(d) - pas / 2:.1f}" y="{MH}" width="{max(pas, 2):.1f}" height="{H - MH - MB}"/>'
                       f'{point}</g>')
    return (f'<svg viewBox="0 0 {L} {H}" role="img" aria-label="Valeur intrinsèque et extrinsèque du stockage, '
            f'par millésime STEO">{axes}'
            f'<polygon class="a-intr" points="{intr} {bas}"/>'
            f'<polygon class="a-extr" points="{tot} {intr_rev}"/>'
            f'<polyline class="l-tot" points="{tot}"/>{"".join(marques)}</svg>')


def page(rows: list[dict], preuves: dict[str, str], maintenant: datetime) -> str:
    der = rows[-1]
    n_courant = sum(r["mode"] == "courant" for r in rows)
    lignes = "".join(
        f"<tr><td>{e(r['millesime_steo'])}</td><td>{e(r['cycle_debut'][:7])} → {e(r['cycle_fin'][:7])}</td>"
        f"<td>{_f(r, 'intrinseque_usd_mmbtu'):.3f}</td><td>{_f(r, 'extrinseque_usd_mmbtu'):.3f}</td>"
        f"<td><b>{_f(r, 'total_usd_mmbtu'):.3f}</b></td><td>{_f(r, 'sigma_par_an'):.2f}</td>"
        f"<td>{'calculé le jour même' if r['mode'] == 'courant' else 'reconstitué'}</td>"
        f"<td><a href=\"indice/stockage_hh/{e(r['millesime_steo'])}.json\" download>.json</a>"
        + (f" · <a href=\"indice/stockage_hh/{e(r['millesime_steo'])}.json.ots\" download>.ots</a> "
           f"({BADGES[preuves[r['millesime_steo']]]})" if preuves.get(r["millesime_steo"], "absente") != "absente"
           else "") + "</td></tr>"
        for r in reversed(rows[-24:]))
    return f"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Indice de valeur du stockage gaz US</title>
<meta name="description" content="Valeur intrinsèque et extrinsèque d'un stockage de gaz US type, implicite dans la courbe Henry Hub de la STEO de l'EIA. Série mensuelle depuis 2011, CSV téléchargeable.">
<style>{CSS}{CSS_INDICE}</style></head>
<body><main>
<p class="discret"><a href="index.html">Desk énergie</a> · indice de valeur du stockage</p>
<h1>Indice de valeur du stockage gaz US</h1>
<p class="chapo">Ce que vaut, chaque mois, un contrat de stockage de gaz d'un an aux États-Unis, d'après la courbe
Henry Hub publiée par l'EIA dans sa prévision à court terme (STEO). Valeur <b>intrinsèque</b> (l'écart saisonnier
de la courbe, verrouillable aujourd'hui) et <b>extrinsèque</b> (la valeur d'option : réagir aux mouvements de prix).
Toutes les données d'entrée sont du domaine public, le calcul est reproductible.</p>
<div class="tuiles">
<div class="tuile"><span>Total, STEO {e(der['millesime_steo'])}</span><b>{_f(der, 'total_usd_mmbtu'):.3f}</b> <small>$/MMBtu de capacité</small></div>
<div class="tuile"><span>Intrinsèque</span><b>{_f(der, 'intrinseque_usd_mmbtu'):.3f}</b></div>
<div class="tuile"><span>Extrinsèque</span><b>{_f(der, 'extrinseque_usd_mmbtu'):.3f}</b> <small>{float(der['part_extrinseque']):.0%} du total</small></div>
<div class="tuile"><span>Points</span><b>{len(rows)}</b> <small>dont {n_courant} calculés le jour même</small></div>
</div>
<section class="carte">
<h3>Valeur par millésime STEO ($/MMBtu de capacité)</h3>
<div class="legende"><span><i class="lg intr"></i>Intrinsèque</span><span><i class="lg extr"></i>Extrinsèque</span>
<span><i class="lg tot"></i>Total</span><span>● calculé le jour de la publication STEO (preuve OpenTimestamps)</span></div>
{svg_serie(rows)}
<p class="note">Survoler un point pour le détail. Contrat à maturité constante : 12 mois à partir du mois qui suit la
publication, donc la saison de départ change d'un mois à l'autre ; comparer un mois à celui de l'année précédente.</p>
</section>
<p><a href="{e(CSV.as_posix())}" download><b>Télécharger la série complète (CSV)</b></a> ·
<a href="{DEPOT}/blob/main/indice/stockage_hh/methodologie.md" rel="noopener">Méthodologie (versionnée)</a> ·
<a href="{DEPOT}/blob/main/indice/stockage_hh/validation.md" rel="noopener">Validation</a> ·
<a href="{DEPOT}/blob/main/CITATION.cff" rel="noopener">Citer</a></p>
<section><h2>Derniers points</h2><div class="defile"><table>
<tr><th>STEO</th><th>Cycle</th><th>Intrinsèque</th><th>Extrinsèque</th><th>Total</th><th>σ (/an)</th><th>Mode</th><th>Fichiers</th></tr>
{lignes}</table></div>
<p class="note">« Reconstitué » : calculé en décembre 2026 à partir des millésimes archivés par l'EIA, avec le
seul spot antérieur à la date de valorisation. Sans preuve d'antériorité, contrairement aux points calculés le
jour même. Montants en $ par MMBtu de capacité de travail : multiplier par la capacité (1 000 000 MMBtu → ×10⁶ $).</p>
</section>
<section><h2>Ce que l'indice n'est pas</h2><ul>
<li>Pas une valeur de marché : la courbe est la prévision de l'EIA, pas les futures NYMEX (dont les prix et les
chiffres qui en dérivent ne peuvent pas être republiés sans licence).</li>
<li>Pas une estimation centrale de l'extrinsèque : c'en est une borne basse. Le plan n'est revu qu'une fois
par mois (« rolling intrinsic »), donc la valeur des pics de prix de quelques jours n'est pas comptée.
Un seul facteur de prix (Ornstein-Uhlenbeck calé sur le spot hors pics d'hiver), pas de ratchets, de bid/ask
ni de coût de financement.</li>
</ul></section>
<footer>Sources : U.S. Energy Information Administration, Short-Term Energy Outlook (série NGHHUUS) et prix spot
Henry Hub quotidien (RNGWHHD), domaine public. Moteur : <a href="https://github.com/AElSama/gas-storage-optimal-switching" rel="noopener">gas_storage</a>.
Analyse statistique, ne constituant pas un conseil en investissement ni une recommandation d'achat ou de vente.
Mise à jour le {maintenant:%Y-%m-%d %H:%M} UTC.</footer>
</main></body></html>
"""


def construire(racine: Path, sortie: Path, maintenant: datetime) -> bool:
    """Écrit indice-stockage.html, le CSV et les fichiers de l'indice dans `sortie`. False s'il n'y a rien."""
    rows = sorted(lire(racine), key=lambda r: r["millesime_steo"])
    if not rows:
        return False
    (sortie / CSV.parent).mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(racine) / CSV, sortie / CSV)
    preuves = {}
    d = Path(racine) / DOSSIER
    (sortie / DOSSIER).mkdir(parents=True, exist_ok=True)
    for f in sorted(d.glob("*.json")):
        shutil.copy2(f, sortie / DOSSIER / f.name)
        ots = f.with_name(f.name + ".ots")
        if ots.exists():
            shutil.copy2(ots, sortie / DOSSIER / ots.name)
            preuves[f.stem] = statut_preuve(ots)
        else:
            preuves[f.stem] = "absente"
    (sortie / "indice-stockage.html").write_text(page(rows, preuves, maintenant), encoding="utf-8")
    return True
