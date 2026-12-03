# Desk énergie

Un desk quant commodities tenu en solo, avec les gestes d'un vrai desk : lire le marché, se faire une vue,
valoriser, prendre position, suivre le risque, faire le bilan. Ce dépôt est la **partie publique** : tout ce
qui *prouve*. Chaque prévision, chaque score et chaque valorisation y est daté par GitHub, donc personne
(moi compris) ne peut réécrire l'histoire.

Ce qui *décide* (journal, positions, P&L, prix bruts, jetons) vit dans un dépôt privé séparé et n'apparaît
jamais ici.

## Les quatre books

| Book | Ce qui sort ici | Rythme | Dossier |
|---|---|---|---|
| Valorisation (le cœur) | Note de 4 pages + notebook : intrinsèque, extrinsèque, couverture, limites | 1 par mois | [`books/valorisation/`](books/valorisation) |
| Fondamental et prévision | Prévisions datées avec intervalle (Henry Hub, stocks US, puis day-ahead France avant 12 h), notées automatiquement | chaque jour ouvré | [`previsions/`](previsions), [`scores/`](scores) |
| Trading | Statistiques de discipline uniquement (nombre de trades, violations de règles) | mensuel | [`books/trading/`](books/trading) |
| Recherche | Note trimestrielle, prépublication | 1 par trimestre | [`books/recherche/`](books/recherche) |

Le moteur de valorisation (switching optimal par Longstaff-Schwartz bivarié, validé contre Ly Vath-Pham et
Carmona-Ludkovski) vient de [gas-storage-optimal-switching](https://github.com/AElSama/gas-storage-optimal-switching).
Note de recherche associée (anglais, 4 pages) : [valorisation et couverture d'un stockage sur la prévision
Henry Hub de l'EIA](https://github.com/AElSama/gas-storage-optimal-switching/blob/main/docs/storage_research_note.pdf).

## Vitrine publique

Une page web, régénérée par GitHub Actions après chaque run de la boucle
([`.github/workflows/vitrine.yml`](.github/workflows/vitrine.yml), code dans
[`boucle/vitrine.py`](boucle/vitrine.py)) : prévisions Henry Hub et stockage US contre la réalité
(intervalles 50/80/90 %), skill cumulé contre le naïf, et pour chaque prévision son `.json`, sa preuve
`.ots` et la marche à suivre pour la vérifier sur opentimestamps.org. Elle ne lit que `previsions/` et
`scores/`. Aperçu local : `python -m boucle vitrine --sortie _site` puis ouvrir `_site/index.html`.

Mise en ligne : *Settings > Pages > Source : GitHub Actions*. Sur un dépôt privé, GitHub Pages
demande un plan payant ; le dépôt est fait pour être public.

## Indice de valeur du stockage gaz US

Chaque mois, la valeur d'un contrat de stockage de gaz d'un an aux États-Unis (intrinsèque, extrinsèque,
total, en $/MMBtu de capacité), implicite dans la courbe Henry Hub de la prévision à court terme de l'EIA
(STEO). Série depuis janvier 2011, téléchargeable en CSV :
[`donnees/derivees/indice_stockage_hh.csv`](donnees/derivees/indice_stockage_hh.csv), un point par
millésime dans [`indice/stockage_hh/`](indice/stockage_hh), page `indice-stockage.html` sur la vitrine.

- Entrées du domaine public uniquement (EIA). Pas de futures NYMEX : leurs prix, et les chiffres qui en
  dérivent, ne peuvent pas être republiés sans licence du CME.
- Méthodologie figée et versionnée : [`indice/stockage_hh/methodologie.md`](indice/stockage_hh/methodologie.md).
  Validation contre des cas à solution connue : [`indice/stockage_hh/validation.md`](indice/stockage_hh/validation.md).
- Chaque jour ouvré, [`.github/workflows/indice-stockage.yml`](.github/workflows/indice-stockage.yml) regarde si
  l'EIA a sorti un nouveau millésime ; si oui, il calcule le point, l'horodate dans Bitcoin et le publie.
- `python -m boucle indice` (millésime courant), `python -m boucle indice --reconstituer 2011-01:2026-11`
  (historique depuis les archives EIA).

## Citer

Le fichier [`CITATION.cff`](CITATION.cff) donne le bouton « Cite this repository » de GitHub. Pour un DOI
gratuit et permanent (Zenodo, géré par le CERN) :

1. Se connecter sur [zenodo.org](https://zenodo.org) avec son compte GitHub.
2. *Profil > GitHub*, activer l'interrupteur en face de `AElSama/desk-energie`.
3. Sur GitHub, publier une release (*Releases > Draft a new release*, tag `v1.0.0`). Zenodo archive le dépôt
   et attribue un DOI en quelques minutes. Chaque release suivante reçoit son propre DOI, plus un DOI
   « toutes versions » qui pointe toujours vers la dernière.
4. Ajouter ce DOI dans `CITATION.cff` (champ `doi:`) et le badge Zenodo en haut de ce README.

## Les règles du desk

1. **Le code produit les chiffres, l'IA écrit, vérifie et résume, l'humain décide.** Aucune IA ne passe d'ordre.
2. **Public = ce qui prouve** (prévisions, scores, notes, valorisations). **Privé = ce qui décide**
   (journal, positions, P&L, prix bruts, jetons).
3. **Jamais de jeton ni de mot de passe dans le code.** Ils vivent dans les secrets GitHub Actions ou dans un
   `.env` local ignoré par git. Le garde-fou ([`outils/garde_fou.py`](outils/garde_fou.py)) bloque tout
   commit qui en contient, en local et en CI.
4. **Toute valorisation est validée contre un cas à solution connue avant d'être publiée.**
5. **Pas de prix bruts EEX ou EPEX republiés**, seulement des calculs dérivés. Les sources sont citées
   (ECMWF et GIE l'exigent).
6. **Analyse, pas conseil.** Rien ici n'est une recommandation d'investissement : pas de signal d'achat ou de
   vente, positions éventuelles déclarées.

Le détail (dates, unités, noms de fichiers, produits) est dans [`CONVENTIONS.md`](CONVENTIONS.md).
Les lectures de référence du desk sont dans [`REFERENCES.md`](REFERENCES.md).

## Structure

```
books/          un dossier par book, avec son README et ses livrables datés
previsions/     prévisions publiées par le bot, en ajout seul, un dossier par cible
scores/         notation des prévisions contre des références naïves (régénéré par le bot)
boucle/         code de la boucle de prévisions
notes/          notes de marché et bilans mensuels
donnees/derivees/  séries calculées, publiables (jamais de prix bruts)
outils/         garde-fou, hooks git, scripts communs
.github/workflows/  tâches automatiques (garde-fou à chaque push)
```

## Installation locale

```bash
pip install -r requirements.txt
git config core.hooksPath outils/hooks   # active le garde-fou avant chaque commit
cp .env.example .env                     # puis remplis tes jetons, jamais commités
pytest
```

Tout tourne sur des outils gratuits : Python, GitHub Actions (offre gratuite), fichiers CSV et Markdown.

---
Sources de données citées dans chaque livrable. Ce dépôt ne contient aucun conseil en investissement.
