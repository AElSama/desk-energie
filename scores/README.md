# Scores des prévisions publiques

Mis à jour le 2026-12-18 12:40 UTC, recalculé à chaque run à partir de
`previsions/` et des données EIA publiées. Skill = 1 - perte du modèle / perte du naïf
(perte quantile moyenne, plus petit = mieux). Skill > 0 : le modèle bat le naïf.

| Cible | Notées | En attente | Skill (pinball) | Couverture 80 % modèle | Couverture 80 % naïf |
|---|---|---|---|---|---|
| hh_spot | 1 | 2 | +14.0% | 100% | 100% |
| stockage_l48 | 2 | 1 | +86.3% | 100% | 50% |

## Modèles en période d'essai

Publiés dans les mêmes fichiers que le modèle, au même instant, sans le remplacer. Comparés sur les
mêmes semaines. Un challenger ne remplace le modèle qu'après 30 prévisions notées au moins.

| Cible | Challenger | Notées | Skill challenger | Skill modèle (mêmes semaines) | Couverture 80 % challenger |
|---|---|---|---|---|---|
| stockage_l48 | m5_meteo_regions_biais_v2b | 2 | +89.8% | +86.3% | 100% |

## Alertes

- hh_spot : 1 prévisions notées, trop peu pour conclure (viser 30 au moins).
- stockage_l48 : 2 prévisions notées, trop peu pour conclure (viser 30 au moins).

Source des réalisations : U.S. Energy Information Administration (EIA), domaine public.
