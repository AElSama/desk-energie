# Conventions du desk

Ces conventions valent pour les deux dépôts (`desk-energie` public, `desk-prive` privé). Elles ne changent
qu'au bilan mensuel, et chaque changement est noté en bas de ce fichier.

## Temps

- **Dates** : ISO 8601, `AAAA-MM-JJ`. Jamais `03/12/26`.
- **Horodatages** : ISO 8601 avec fuseau. Les scripts écrivent en UTC (`2027-01-04T10:42:00Z`) ; les humains
  écrivent en heure de Paris avec décalage (`2027-01-04T11:42+01:00`).
- **Jour de livraison** électricité et gaz européens : heure de Paris (Europe/Paris), changements d'heure
  inclus (journées de 23 h et 25 h). Gaz américain : heure de New York pour les échéances CME.
- **Pointe (peak)** France : 8 h à 20 h, jours ouvrés, heure de Paris. **Base** : les 24 h.
- Le day-ahead européen est au pas de 15 minutes depuis le 1er octobre 2025 : on prévoit les **moyennes base
  et pointe** du lendemain, pas chaque quart d'heure.

## Unités

| Grandeur | Unité | Exemple de colonne |
|---|---|---|
| Prix électricité, gaz européen | €/MWh | `prix_eur_mwh` |
| Prix gaz américain | $/MMBtu | `prix_usd_mmbtu` |
| Volume énergie | MWh (ou MMBtu pour Henry Hub) | `volume_mwh` |
| Puissance | MW | `puissance_mw` |
| Stock gaz | TWh (AGSI+), Bcf (EIA) | `stock_twh` |
| Montants | € ou $, avec la devise dans le nom de colonne | `pnl_usd` |

L'unité est **toujours dans le nom de la colonne**. Conversion utile : 1 MWh = 3,412 MMBtu.

## Produits et échéances

Notation : `HUB-PRODUIT-ECHEANCE`, par exemple :

| Code | Sens |
|---|---|
| `TTF-M-2027-02` | TTF, mois de février 2027 |
| `TTF-Q-2027-Q3` | TTF, trimestre 3 2027 |
| `TTF-S-2027-ETE` / `TTF-S-2027-HIV` | Saison été (avr.-sept.) / hiver (oct. 2027-mars 2028) |
| `TTF-Y-2028` | Année calendaire 2028 |
| `FR-BASE-M-2027-02`, `FR-PEAK-Q-2027-Q1` | Électricité France, base ou pointe |
| `PEG-DA-2027-01-05` | PEG, day-ahead pour livraison le 5 janvier 2027 |
| `HH-M-2027-03` | Henry Hub, mois de mars 2027 |

Les relatifs (`M+1`, `Q+1`) ne servent qu'à l'affichage : en fichier, toujours l'échéance absolue.

## Fichiers

- Noms en minuscules, sans accents ni espaces, mots séparés par `_`, date en tête quand le fichier est daté :
  `2027-01-04_prevision_fr_da.csv`, `2027-01_valorisation_stockage.md`.
- Tableaux en **CSV** (séparateur virgule, point décimal, UTF-8, une ligne d'en-tête). Paramètres en **YAML**.
  Textes en **Markdown**.
- `previsions/` est en **ajout seul** : un dossier par cible (`hh_spot/`, `stockage_l48/`, plus tard
  `fr_da/`), un fichier par émission, jamais modifié après publication. Une erreur se corrige par une
  nouvelle émission qui cite l'original. Le format exact de chaque cible est documenté dans `boucle/`.
- `scores/` est régénéré par le bot à partir des prévisions et des valeurs réalisées.

## Public ou privé

| Va dans `desk-energie` (public) | Va dans `desk-prive` (privé) |
|---|---|
| Prévisions, intervalles, scores | Journal du matin, journal des trades |
| Valeurs réalisées **du domaine public** (EIA) nécessaires pour vérifier un score | |
| Valorisations, notes, notebooks | Positions, P&L, budget, règles du book |
| Séries **dérivées** (spreads calculés, moyennes, indicateurs) | **Prix bruts** EEX, EPEX, ICE, archives de courbes |
| Statistiques de discipline (trades, violations) | Relevés du courtier |
| Code, tests | Jetons, clés d'API (et encore : dans `.env` ou les secrets GitHub, jamais dans un fichier versionné) |

Les données de l'EIA sont du domaine public : on peut publier les valeurs réalisées (spot Henry Hub,
variation de stock) qui servent à noter les prévisions, avec la source citée. Les prix des bourses (EEX,
EPEX, ICE, CME), non.

En cas de doute : **privé**. On peut toujours publier plus tard, on ne dépublie jamais vraiment.

## Secrets

- Jetons (ENTSO-E, AGSI+, EIA, courtier) : variables d'environnement. En local dans `.env` (ignoré par git),
  sur GitHub dans *Settings > Secrets and variables > Actions*.
- Le code lit `os.environ["ENTSOE_TOKEN"]`, jamais une valeur écrite en dur.
- `outils/garde_fou.py` refuse les commits qui contiennent un secret probable ou un fichier de prix brut.

## Sources

Chaque livrable finit par une section **Sources** : fournisseur, jeu de données, date de récupération.
Mentions obligatoires : ECMWF (licence CC-BY 4.0), GIE AGSI+ (« Source: GIE AGSI+ »), ENTSO-E Transparency
Platform, RTE éCO2mix, EIA.

## Journal des changements de conventions

| Date | Changement |
|---|---|
| 2026-12-03 | Version initiale. |
