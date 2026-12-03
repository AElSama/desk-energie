# Boucle de prévisions publiques

Chaque jour ouvré à 06:15 UTC, GitHub Actions télécharge les données publiques de l'EIA,
émet les prévisions dues dans `previsions/`, les ancre dans la blockchain Bitcoin
(OpenTimestamps), note celles qui sont échues dans `scores/`, puis pousse le tout. Une
prévision publiée ne se modifie plus : le garde-fou (`python -m boucle garde`) refuse toute
modification, suppression, antidatage ou prévision sans preuve `.ots`.

## Preuve d'absence de look-ahead : comment la vérifier

Chaque prévision `previsions/<cible>/<fichier>.json` a sa preuve `<fichier>.json.ots`.
Pour vérifier : télécharger les deux fichiers, les déposer sur https://opentimestamps.org ;
le site affiche le bloc Bitcoin qui atteste l'existence de la prévision et sa date. Il suffit
que cette date précède la date cible (et la publication EIA) pour exclure tout look-ahead.

Pourquoi c'est solide : la preuve s'engage sur l'empreinte SHA-256 du fichier (un octet modifié
et elle tombe), et la date vient d'un bloc Bitcoin, qu'on ne peut pas antidater. Pas besoin de
faire confiance à GitHub, aux dates de commit (falsifiables) ni à moi. La preuve est « en
attente » quelques heures après l'émission, puis le run suivant la complète avec le bloc.
En ligne de commande : `pip install opentimestamps-client && ots verify fichier.json.ots`
(nécessite un nœud Bitcoin local, sinon passer par le site).

Garde-fous complémentaires : le bot n'émet une prévision de stockage qu'avant le jeudi 14:00 UTC
du rapport, et une prévision Henry Hub n'utilise que des données datées d'avant son émission.

## Cibles

| Cible | Quoi | Quand | Benchmark naïf |
|---|---|---|---|
| `hh_spot` | Prix spot Henry Hub (EIA RNGWHHD), $/MMBtu, à J+7 calendaires (repoussé au lundi si week-end) | Le jeudi (l'EIA met le spot à jour le mercredi), vendredi en rattrapage | Marche aléatoire, vol historique 3 ans |
| `stockage_l48` | Variation hebdo du stock de gaz US Lower 48 (EIA), Bcf | Dès que la semaine précédente est publiée, et avant le jeudi 14:00 UTC du rapport | Moyenne 5 ans de la même semaine |

Chaque prévision donne 7 quantiles (5 % à 95 %) pour le modèle ET pour le naïf, figés au même
moment. Le score est la perte quantile moyenne (pinball). Skill = 1 - perte modèle / perte naïf.

## Modèles v0 (volontairement simples)

- `hh_spot` : médiane = dernier prix (aucune prétention directionnelle), incertitude par
  volatilité EWMA (lambda 0,94) et quantiles empiriques des rendements standardisés.
- `stockage_l48` : moyenne 5 ans + alpha + beta × écart moyen des 4 dernières semaines à leur
  moyenne 5 ans (les anomalies météo persistent). Quantiles des résidus de la même saison.

## Backtest walk-forward (données jusqu'au 1er décembre 2026)

Ce n'est pas une preuve : le modèle a été choisi en connaissant le passé. Seules les
prévisions horodatées dans `previsions/` prouvent quelque chose.

| Cible | Période | n | Skill pinball | Couverture 80 % modèle / naïf | Erreur absolue moyenne modèle / naïf |
|---|---|---|---|---|---|
| `hh_spot` | 2016 à 2026, hebdo | 568 | +1,4 % | 82 % / 74 % | 0,375 / 0,375 $/MMBtu |
| `stockage_l48` | 2017 à 2026, hebdo | 466 | +1,3 % | 78 % / 78 % | 30,1 / 30,1 Bcf |

Lecture honnête : le modèle bat à peine le naïf. Sur le Henry Hub, il calibre mieux le
risque (82 % de couverture pour 80 % visés, contre 74 % pour le naïf) mais ne prédit pas la
direction. Sur le stockage, l'écart de 30 Bcf est loin des 5 à 7 Bcf du consensus des
analystes : il manque la météo (degrés-jours NOAA, domaine public), c'est la prochaine étape.

## Règles et limites

- Données : U.S. Energy Information Administration, domaine public, réutilisation libre avec
  mention de la source. Aucune clé d'API, aucun secret. Les fichiers bruts ne sont pas versionnés
  (cache local `boucle/.cache/`, ignoré par git) ; seules les valeurs réalisées utilisées pour
  noter figurent dans `scores/`, pour que chacun puisse vérifier.
- TTF n'est pas couvert : les prix ICE Endex sont sous licence et ne peuvent pas être republiés.
- Bitcoin atteste l'existence quelques heures après l'émission (temps d'agrégation des
  calendriers). Les marges sont larges : 7 jours pour le Henry Hub, en général 6 jours pour le
  stockage (émission le vendredi). Pour une émission de rattrapage le jeudi matin, vérifier que
  le bloc précède bien 14:30 UTC.
- Si les calendriers OpenTimestamps sont injoignables, le run échoue et rien n'est publié ce
  jour-là : on préfère perdre une prévision que publier une prévision non prouvée.
- Les prévisions Henry Hub hebdomadaires ne se chevauchent pas, donc chaque score compte.
  Moins de 30 prévisions notées : trop tôt pour conclure (le résumé le signale).

## Commandes

```bash
pip install -r boucle/requirements.txt
python -m pytest boucle/tests       # tests sur données synthétiques, sans réseau
python -m boucle prevoir            # émet ce qui est dû, n'écrase jamais rien
python -m boucle noter              # recalcule scores/
python -m boucle backtest           # backtest walk-forward
python -m boucle garde --base <sha> # vérifie l'ajout seul dans previsions/
```
