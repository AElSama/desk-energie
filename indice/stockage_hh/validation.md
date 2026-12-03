# Indice de valeur du stockage gaz US : validation (méthodologie v1)

Chiffres établis le 2026-12-03. Les tests marqués « test » tournent à chaque exécution de la boucle
(`boucle/tests/test_indice_stockage.py`) : si l'un échoue, rien n'est publié ce jour-là.

## 1. Cas à solution connue : courbe à deux niveaux (test)

Courbe à 2 $/MMBtu de février à septembre 2027, 4 $/MMBtu d'octobre 2027 à janvier 2028, valorisée le
2027-01-15. Le plan optimal est évident : remplir pendant les 120 derniers jours bon marché, vider pendant
les 60 premiers jours chers. Sans actualisation, la valeur est exactement
4 - 0,02 - (2 × 1,01 + 0,02) = **1,94 $/MMBtu**.

| Calcul | r = 0 | r = 4 % |
|---|---|---|
| Formule fermée (flux actualisés au jour près) | 1,9400 | 1,8600 |
| DP quotidienne de `gas_storage` | 1,9400 (écart < 1e-9) | 1,8600 (écart < 1e-9) |
| DP mensuelle de l'indice | 1,9400 (écart < 1e-12) | à 0,2 % près (flux au milieu du mois) |

## 2. Sans volatilité, le rolling intrinsic redonne l'intrinsèque (test)

Avec sigma = 1e-6, le rolling intrinsic égale l'intrinsèque à 1e-6 près, avec un IC nul : l'extrinsèque
publié ne contient aucun biais de méthode. Avec de la volatilité, il est significativement positif (la
stratégie contient l'intrinsèque, elle ne peut que gagner en espérance). Graine fixe : résultat
reproductible au bit près (test).

## 3. Contrôle croisé sur les 189 millésimes publiés

Chaque point compare l'intrinsèque mensuelle de l'indice à la DP quotidienne indépendante de `gas_storage`
sur la même courbe. Écart relatif médian : 0,10 %. Les plus gros écarts relatifs (jusqu'à 65 %) portent
tous sur des intrinsèques quasi nulles (0,001 à 0,11 $/MMBtu) ; l'écart absolu ne dépasse jamais
0,0025 $/MMBtu. Il vient du calendrier : au pas quotidien, on peut injecter en fin de mois et soutirer en
début de mois suivant, ce que la DP mensuelle, qui actualise au milieu du mois, ne voit pas. D'où la règle
du contrôle : 1 % **ou** 0,005 $/MMBtu.

## 4. Bruit Monte-Carlo (millésime 2026-11)

| Trajectoires | Graine | Total | IC 95 % |
|---|---|---|---|
| 1 000 | 83 | 0,854 | ± 0,017 |
| **4 000 (retenu)** | **83** | **0,844** | **± 0,008** |
| 4 000 | 1 | 0,847 | ± 0,008 |
| 4 000 | 2 | 0,848 | ± 0,008 |
| 16 000 | 83 | 0,851 | ± 0,004 |

Intrinsèque : 0,795. Les graines et les tailles d'échantillon donnent des totaux compatibles avec leurs IC.
Sur toute la série, la demi-largeur de l'IC 95 % ne dépasse pas 0,039 $/MMBtu ; un seul extrinsèque est
négatif (-0,003), à l'intérieur de son IC.

## 5. Ce que la série montre, et ce qu'il faut vérifier avant d'y croire

- Intrinsèque médiane 0,28 $/MMBtu, de 0 à 1,95 ; extrinsèque médian 0,12, de 0 à 0,45.
- Le maximum (millésime 2026-01, intrinsèque 1,95) correspond à une courbe STEO qui va de 2,66 $ au
  printemps 2026 à 5,07 $ en janvier 2027 : un contango saisonnier de 2,4 $, cohérent avec la valeur.
- L'extrinsèque suit surtout sigma (corrélation 0,52 sur la série) et peu kappa (-0,12). Comme kappa
  est mal identifié sur le spot, une part des mouvements d'un mois à l'autre vient du calage, pas de la
  courbe : la colonne `sigma_par_an` est publiée pour qu'on puisse le voir.
- Borne basse assumée (voir la méthodologie) : sur le millésime 2026-11, une valorisation au pas
  quotidien (LSMC de `gas_storage`) donnait un extrinsèque de 0,26 à 0,28 contre 0,05 ici. Mais sur les
  courbes à plusieurs cycles, sa politique perdait 10 à 24 % de l'intrinsèque même sans volatilité, donc
  on ne la publie pas.

## 6. Données manquantes

Les archives de l'EIA n'ont pas de millésime propre pour novembre et décembre 2013 (les fichiers servis
sont ceux d'octobre 2013) : ces deux mois manquent, plutôt que d'être dupliqués.
