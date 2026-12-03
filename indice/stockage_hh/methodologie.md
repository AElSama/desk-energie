# Indice de valeur du stockage gaz US : méthodologie

Version en vigueur : **v1** (2026-12-03). Code : [`boucle/indice_stockage.py`](../../boucle/indice_stockage.py).
Toute modification crée une nouvelle version, datée dans le journal en bas de page. Les points déjà publiés
ne sont jamais recalculés : chacun porte la version qui l'a produit (colonne `methodologie`).

## Ce que mesure l'indice

La valeur, en $ par MMBtu de capacité de travail, d'un contrat de stockage de gaz d'un an aux États-Unis,
d'après la courbe Henry Hub de la prévision à court terme de l'EIA (Short-Term Energy Outlook, STEO).
Un point par millésime STEO, donc un par mois, depuis janvier 2011.

- **Intrinsèque** : ce que rapporte le meilleur plan d'injection et de soutirage figé sur la courbe du jour
  (acheter l'été, revendre l'hiver), coûts compris.
- **Extrinsèque** : ce qu'ajoute la possibilité de revoir ce plan quand la courbe bouge.
- **Total** = intrinsèque + extrinsèque.

Ce n'est **pas une valeur de marché** : la courbe est la prévision de l'EIA, pas les futures NYMEX. Les
prix du CME, et les chiffres calculés à partir d'eux, ne peuvent pas être republiés sans licence. La STEO
est du domaine public, ce qui rend l'indice publiable et reproductible par n'importe qui.

## Entrées (toutes du domaine public)

| Entrée | Source | Usage |
|---|---|---|
| Courbe | EIA STEO, série `NGHHUUS` (Henry Hub spot, moyenne mensuelle, $/MMBtu), millésime du mois | Prix de chacun des 12 mois du cycle |
| Spot quotidien | EIA, série `RNGWHHD` | Calage de la volatilité, 3 ans strictement antérieurs à la valorisation |

Avant 2011, la STEO publie le Henry Hub en $/Mcf (`NGHHMCF`) : la série commence donc en janvier 2011.

## Paramètres figés (v1)

| Paramètre | Valeur |
|---|---|
| Capacité | 1 (résultats par MMBtu de capacité) |
| Remplissage complet à plein débit | 120 jours |
| Vidange complète à plein débit | 60 jours |
| Coût variable d'injection / de soutirage | 0,02 / 0,02 $/MMBtu |
| Gaz consommé à l'injection | 1 % |
| Taux d'actualisation | 4 % par an, flux au milieu du mois |
| Cycle | 12 mois à partir du 1er du mois qui suit la valorisation ; part vide ; le gaz restant à la fin ne vaut rien |
| Date de valorisation | date de prévision imprimée dans le fichier STEO (depuis 2024) ; avant, premier jeudi du mois |
| Calage | estimateur robuste de `gas_storage.market.calibrate_ou` (rendements écrêtés à 1 % / 99 %, sigma par MAD) sur 3 ans de spot |
| Simulation | 4 000 trajectoires, graine 83 |

Maturité constante : le cycle glisse d'un mois à chaque millésime. Il n'y a pas de saut le jour où l'on passe
d'une année de stockage à la suivante, mais la saison de départ change : un point de novembre se compare au
novembre de l'année précédente.

## Modèle de prix

Un facteur d'Ornstein-Uhlenbeck sur le log du spot, centré sur la courbe :
`S_T = F(0, T) exp(Y_T - v(T)/2)`, `dY = -kappa Y dt + sigma dW`, `v(t) = sigma² (1 - e^(-2 kappa t)) / (2 kappa)`.
La courbe vue en t en découle et reste une martingale :
`F(t, T) = F(0, T) exp(e^(-kappa (T - t)) Y_t - e^(-2 kappa (T - t)) v(t) / 2)`, moyennée sur les jours de
chaque mois de livraison. Les pics d'hiver sont exclus de sigma par le calage robuste.

## Calcul

1. **Intrinsèque** : programmation dynamique exacte au pas mensuel sur la courbe STEO. Stock sur une grille
   de pas 1/120 (un jour d'injection = 1 pas, un jour de soutirage = 2 pas), volume net par mois borné par
   le débit et le nombre de jours du mois.
2. **Total : « rolling intrinsic »** (Gray et Khandelwal 2004 ; Lai, Margot et Secomandi 2010). Au début de
   chaque mois du cycle, sur chaque trajectoire, on recalcule l'intrinsèque sur la courbe du moment à
   partir du stock courant, et on exécute le volume du mois au prix forward de ce mois. C'est une stratégie
   admissible, donc une **borne basse** de la vraie valeur.
3. **Extrinsèque** = total - intrinsèque. Sans volatilité, le rolling intrinsic redonne exactement
   l'intrinsèque : l'extrinsèque ne contient aucun biais de méthode, seulement le bruit Monte-Carlo
   (demi-largeur de l'IC 95 % publiée, `ic95_usd_mmbtu`).
4. **Contrôle avant publication** : l'intrinsèque mensuelle doit égaler à 1 % près (ou à 0,005 $/MMBtu
   près, quand elle est proche de zéro) l'intrinsèque au pas quotidien calculée par le moteur indépendant [`gas_storage`](https://github.com/AElSama/gas-storage-optimal-switching)
   sur la même courbe. Sinon, rien n'est publié. L'écart est publié avec chaque point.

## Ce que l'indice sous-estime, et pourquoi c'est assumé

Le rolling intrinsic ne revoit le plan qu'une fois par mois : il capte la valeur des déformations de la
courbe entre mois, pas celle des variations quotidiennes du spot (vendre un pic de trois jours en janvier).
Avec un retour à la moyenne rapide (demi-vie de quelques semaines quand kappa est grand), cette seconde
part domine. L'extrinsèque publié est donc **prudent**, nettement en dessous de ce que donnerait une
valorisation au pas quotidien.

Pourquoi ne pas publier la valorisation quotidienne (LSMC de `gas_storage`) : testée sur les millésimes
STEO, sa politique perd entre 10 et 24 % de l'intrinsèque quand la courbe offre plusieurs cycles dans
l'année (par exemple décembre bon marché puis janvier cher). L'extrinsèque qui en sort dépend alors plus
de la grille que du marché. Une borne basse exacte vaut mieux qu'une estimation centrale fragile pour un
indice publié.

Autres limites : un seul facteur de prix ; kappa mal identifié sur le spot (il varie beaucoup selon la
fenêtre, et l'extrinsèque avec lui) ; pas de contrainte de stock à date (ratchets), de bid/ask ni de coût de
financement du stock.

## Fichiers publiés

- `indice/stockage_hh/AAAA-MM.json` : un point par millésime, jamais modifié, avec sa preuve OpenTimestamps
  (`.json.ots`) pour les points calculés le jour même.
- `donnees/derivees/indice_stockage_hh.csv` : la série complète, régénérée à partir des JSON.
- Colonne `mode` : `courant` si le point a été calculé le jour où la boucle a vu le millésime (preuve
  d'antériorité), `reconstitue` s'il a été calculé après coup depuis les archives de l'EIA. Un point
  reconstitué n'utilise que la courbe de son millésime et le spot antérieur à sa date de valorisation,
  mais il a été produit en décembre 2026, avec un code écrit en connaissant l'histoire.

## Journal des versions

| Version | Date | Changement |
|---|---|---|
| v1 | 2026-12-03 | Version initiale. Historique reconstitué de 2011-01 à 2026-11. |
