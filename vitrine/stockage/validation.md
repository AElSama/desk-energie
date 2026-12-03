# Validation de la démo de stockage (2026-12-03)

Moteur : `moteur.js` (programmation dynamique sur treillis, dans le navigateur). Référence : package
`gas_storage` du dépôt public [gas-storage-optimal-switching](https://github.com/AElSama/gas-storage-optimal-switching)
(LSMC découplé, mémoire de DU), même modèle de prix, même installation, même courbe stylisée.
Références figées dans `reference_gas_storage.json` par `generer_reference.py` (N = 2 000 trajectoires
backward, 20 000 forward, graines 83/84). Le test `tests/test_demo_stockage.py` rejoue la comparaison à
chaque push.

Installation : année avril 2027 → mars 2028, valorisée au 2026-12-01, part vide, finit vide, coûts
0,02 $/MMBtu, fuel 1 %, taux 4 %. Courbe : 3,00 + écart/2 · cos(2π (mois − janvier)/12) $/MMBtu.
Valeurs en $ par MMBtu de capacité utile.

## Cas à solution connue

1. **Valeur intrinsèque** : même programme dynamique exact des deux côtés. Écart < 1e-6 sur les six cas,
   deltas intrinsèques (volume net actualisé par mois) identiques à 1e-6.
2. **σ → 0** : la valeur totale du treillis est égale à l'intrinsèque (écart relatif < 1e-6). Le LSMC donne
   1,1518 contre 1,1567, soit −0,4 % : c'est son biais de borne basse.
3. **Cohérence interne** : la passe avant (cash-flows espérés sous la politique optimale) redonne la valeur
   de la passe arrière à 1e-9.

## Valeur totale contre le LSMC

| σ | κ | jours inj. / sout. | écart | Intr. gas_storage | Intr. démo | LSMC ± IC95 | Démo | Démo / LSMC | max \|Δ delta\| |
|---|---|---|---|---|---|---|---|---|---|
| 0.001 | 13 | 120 / 60 | 1.5 | 1.1567 | 1.1567 | 1.1518 ± 0.0000 | 1.1567 | +0.4 % | 0.099 |
| 0.78 | 13 | 120 / 60 | 1.5 | 1.1567 | 1.1567 | 1.4659 ± 0.0054 | 1.4844 | +1.3 % | 0.048 |
| 0.5 | 30 | 120 / 60 | 1.5 | 1.1567 | 1.1567 | 1.2799 ± 0.0018 | 1.2914 | +0.9 % | 0.023 |
| 1.5 | 5 | 120 / 60 | 1.5 | 1.1567 | 1.1567 | 1.9842 ± 0.0196 | 2.0259 | +2.1 % | 0.063 |
| 0.78 | 13 | 90 / 45 | 1.5 | 1.2398 | 1.2398 | 1.6315 ± 0.0057 | 1.6488 | +1.1 % | 0.036 |
| 0.78 | 13 | 180 / 30 | 0.5 | 0.2738 | 0.2738 | 0.8093 ± 0.0046 | 0.8226 | +1.6 % | 0.014 |

Lecture : la démo est toujours au-dessus du LSMC, qui est une borne basse (politique sous-optimale). L'écart
a deux sources de signes opposés à la vérité : le biais bas du LSMC (−0,4 % à σ → 0, davantage quand la vol
monte) et un biais haut du treillis dû au pas de la grille de prix. Ce dernier, mesuré en raffinant la
grille (pas de 0,5 à 0,2 écart-type journalier), vaut +0,3 % (σ = 0,78, κ = 13) à +0,8 % (σ = 2,5, κ = 2).
La vraie valeur est donc encadrée à environ 2 % près, ce qui suffit à une démonstration.

Les deltas LSMC sont trajectoriels (20 000 chemins) et bruités ; l'écart maximal par contrat reste sous
0,07 MMBtu par MMBtu de capacité hors cas σ → 0, où des mois de prix égaux rendent la répartition
arbitraire (un mois de plus ou de moins dans le plan, même valeur).

## Limites du contrôle

- La référence partage le modèle de prix : ce contrôle valide la résolution numérique, pas le modèle.
- Courbe stylisée uniquement ; aucun prix de bourse n'entre dans la démo ni dans ces références.
