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

Garde-fous complémentaires : le bot n'émet une prévision de stockage qu'avant 14:00 UTC le jour du rapport (jeudi, mais mercredi ou vendredi les semaines de férié, `calendrier_eia.py`)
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

## Modèle v1 du stockage : la météo (décembre 2026)

`m5_anomalie_meteo_v1` = v0 + gamma_h × écart HDD + gamma_c × écart CDD de la semaine cible à ceux
des 5 mêmes semaines que le naïf. Degrés-jours NOAA CPC (`meteo.py`, domaine public, sans clé) :
HDD pondérés par les clients chauffés au gaz, CDD pondérés par la population, ligne CONUS.

Ce que le modèle sait à l'émission (premier run à 06:15 UTC après la publication du rapport de la
semaine précédente, en général le vendredi), et rien de plus : les observations jusqu'à
E-3 (délai de mise en ligne constaté chez CPC) et les prévisions NOAA émises au plus tard la veille,
archivées par CPC depuis 2014. Un vendredi, la semaine cible (samedi à vendredi) est à moitié écoulée :
4 jours observés, 3 jours prévus. Le backtest rejoue exactement cette règle (`meteo.connu_a`).
Si NOAA est injoignable, la boucle publie le v0 et le nom du modèle dans le fichier le dit.

| Variante (2016 à 2026, n = 467) | Skill pinball | Erreur absolue moyenne | Couverture 80 % |
|---|---|---|---|
| v0 (sans météo) | +1,2 % | 30,0 Bcf | 78 % |
| **v1 : observé jusqu'à E-3 + prévisions NOAA** | **+40,6 %** | **18,6 Bcf** | **73 %** |
| v1 sans prévisions (jours manquants = climatologie) | +27,7 % | 21,6 Bcf | 70 % |
| v1 « oracle » (météo réalisée de toute la semaine) | +42,2 % | 18,2 Bcf | 75 % |

Pourquoi +40 % n'est pas une fuite : le gain vient surtout de ce que la semaine cible est en grande
partie passée à l'émission, ce que font aussi les analystes. L'oracle, qui triche avec la météo
réalisée, ne fait que 1,6 point de mieux : les prévisions à 1-3 jours sont déjà très bonnes, et
la vraie météo n'apporte presque rien en plus. Le gain tient sur les deux sous-périodes (+36 % en
2016-2020, +45 % en 2021-2026) et se concentre en hiver (+58 %, contre +10 % l'été, où la
climatisation pèse moins et de façon moins linéaire). Limites : intervalles trop étroits (73 %
de couverture pour 80 % visés, car les résidus d'apprentissage sont calculés avec la météo observée,
plus précise que celle dont on dispose à l'émission) et 18,6 Bcf d'erreur, encore loin des 5 à
7 Bcf du consensus (qui utilise aussi les flux de pipeline, la production et le nucléaire).

Correction du 3 décembre 2026 (calendrier des rapports). Le premier backtest supposait que le
rapport de stockage sort toujours le jeudi et émettait donc chaque vendredi. Or les semaines de férié
fédéral le mardi ou le mercredi, l'EIA publie le vendredi à 10:30 (New York) : le backtest prévoyait
alors à 06:15 UTC avec un stock pas encore publié. C'est une fuite, sur 14 semaines de 2016 à 2026
(13 rapports publiés le vendredi, un le lundi 29 décembre 2025 : Veterans Day, 4 juillet,
Juneteenth, Noël, Nouvel An). Les dates de publication suivent maintenant la règle
publiée par l'EIA, plus deux fermetures décidées au dernier moment (`calendrier_eia.py`), et le
backtest émet au premier run qui suit la vraie publication (jeudi, vendredi, lundi ou mardi selon
la semaine). Effet mesuré : skill du v1 de +40,63 % à +40,59 % (-0,04 point, 467 prévisions) ;
sur les 28 semaines notables dont l'émission change, +52,3 % avant et +51,8 % après. Le v0 ne
change pas. Le gain de la météo ne venait donc pas de cette fuite, mais elle est corrigée. En
production, la boucle prend toujours la dernière semaine réellement publiée, donc elle n'était pas
concernée. Seule la limite d'émission supposait un jeudi : elle suit désormais le même calendrier.
Aucune prévision déjà publiée n'est modifiée.

## Challenger v2 du stockage : en période d'essai (décembre 2026)

`m5_meteo_regions_biais_v2b` (`stockage_v2.py`) est publié **à côté** du v1, dans le même fichier et au même
instant (champ `challenger`), sans le remplacer. Les scores le comparent au v1 sur les mêmes semaines
(`scores/README.md`, section « Modèles en période d'essai »). Il ne remplacera le v1 qu'après 30 prévisions
notées au moins, et seulement s'il le bat aussi en temps réel. Mêmes sources que le v1 (stock EIA,
degrés-jours NOAA CPC), même règle d'information à l'émission. Si NOAA est injoignable, la prévision part
sans challenger.

Trois changements, testés un par un dans le labo (walk-forward, mêmes semaines, n = 447, 2017 à 2026) :

| Étape | Erreur absolue moyenne | Ce qui change |
|---|---|---|
| v1 en production | 18,1 Bcf | |
| + biais qui persiste | 15,1 Bcf | résidu du modèle météo des semaines passées, au lieu de l'anomalie brute |
| + réponse à la météo selon la saison | 12,8 Bcf | écarts HDD et CDD multipliés par leur niveau normal |
| + météo par région | **12,1 Bcf** | écarts HDD des groupes East, Midwest, South Central, Mountain+Pacific |

Pourquoi le biais compte : l'écart à la moyenne 5 ans mélange la météo et le reste (production, GNL,
nucléaire). Le v1 prolongeait l'écart brut des 4 dernières semaines, météo comprise ; le v2 ne prolonge que ce
que la météo n'explique pas, et ce reste persiste d'une semaine à l'autre.

Backtest public (`python -m boucle backtest`, 2016 à 2026, n = 462, mêmes semaines) :

| Modèle | Skill pinball | Erreur absolue moyenne | Couverture 80 % | Semaines où il bat le naïf |
|---|---|---|---|---|
| v1 | +41,6 % | 18,2 Bcf | 73 % | 71 % |
| **v2 challenger** | **+59,4 %** | **12,3 Bcf** | 74 % | 87 % |

Contrôles :
- le gain tient sur les deux moitiés de la période (+32 % puis +30 % de perte en moins que le v1, t = 10) et
  en hiver comme en été (14,7 et 10,4 Bcf, contre 20,5 et 16,6 pour le v1) ;
- oracle (météo réalisée de toute la semaine) : 11,8 Bcf. Tricher sur la météo n'apporte presque rien : le gain
  ne vient pas d'une fuite météo ;
- test de fuite : le futur des observations (après E-3) et du stock (après la semaine L) brouillé ou fourni en
  entier ne change aucune prévision (`tests/test_stockage_v2.py`, et 19 dates réelles au labo) ;
- biais de sélection : une vingtaine de variantes ont été essayées sur ce même historique avant de retenir
  celle-ci. Le backtest surestime donc un peu le gain : c'est pour ça que le v2 passe d'abord en essai,
  horodaté, plutôt qu'en production.

Limites : intervalles encore trop étroits (74 % de couverture pour 80 % visés, même cause que le v1) ; 12 Bcf
d'erreur, encore loin des 5 à 7 Bcf du consensus des analystes, qui suivent les flux des gazoducs au jour le
jour (données sous licence). Testé et non retenu : le gaz brûlé dans les centrales (EIA-930, quotidien) gagne
0,8 Bcf depuis 2021 mais pas de façon significative (t = 1,6) et le backtest utilise des données révisées ;
les écarts régionaux du rapport EIA de la semaine précédente (0,2 Bcf).

### v2b : des intervalles qui s'élargissent par grand froid au sud (décembre 2026)

Les grosses erreurs ne tombent pas au hasard. Quand le South Central (Texas, Louisiane) a plus de 50
degrés-jours de chauffage au-dessus de la normale sur la semaine, l'erreur du v2 passe de 12 à 22 Bcf en moyenne
(17 semaines sur 447) : le froid y gèle aussi les puits, et nos données ne voient pas la production. Le v2b garde
la même médiane que le v2 mais prédit la taille de l'erreur (résidus hors échantillon, leave-one-out, selon le
niveau normal de chauffage et le froid anormal au sud), et signale ces semaines (`semaine_a_risque`).

| Labo, 2017 à 2026, n = 447 | Couverture 80 % | Couverture 80 %, semaines froides au sud (n = 64) | Largeur moyenne 10-90 % |
|---|---|---|---|
| v2 (résidus de la même saison) | 74 % | 70 % | 35 Bcf |
| **v2b** | **79 %** | **88 %** | 38 Bcf (55 par froid au sud) |

Perte pinball -1,8 % (t = 2,3), couverture meilleure sur les deux moitiés (72 % → 76 %, 77 % → 81 %).
Backtest public : skill +60,2 %, couverture 78 %. Le seuil de 50 degrés-jours a été choisi en regardant ces
données : il sert d'alerte, pas de paramètre du modèle (l'élargissement, lui, est continu).

Henry Hub : testé, rien gagné. Révision de la prévision NOAA entre la dernière cotation et
l'émission, appliquée en hiver à la médiane avec un coefficient réestimé chaque semaine : -0,3 %
de skill par rapport au v0 hors échantillon (2017 à 2026, n = 489). Le marché intègre la météo plus
vite que nous ; le modèle Henry Hub reste donc le v0.

## Backtest walk-forward (données jusqu'au 1er décembre 2026)

Ce n'est pas une preuve : le modèle a été choisi en connaissant le passé. Seules les
prévisions horodatées dans `previsions/` prouvent quelque chose.

| Cible | Période | n | Skill pinball | Couverture 80 % modèle / naïf | Erreur absolue moyenne modèle / naïf |
|---|---|---|---|---|---|
| `hh_spot` | 2016 à 2026, hebdo | 568 | +1,4 % | 82 % / 74 % | 0,375 / 0,375 $/MMBtu |
| `stockage_l48` v0 | 2017 à 2026, hebdo | 466 | +1,3 % | 78 % / 78 % | 30,1 / 30,1 Bcf |
| `stockage_l48` v1 météo | 2016 à 2026, hebdo | 467 | +40,6 % | 73 % / 78 % | 18,6 / 30,1 Bcf |
| `stockage_l48` v2b challenger (essai) | 2016 à 2026, hebdo | 462 | +60,2 % | 78 % / 78 % | 12,3 / 29,9 Bcf |

Lecture honnête : le modèle bat à peine le naïf. Sur le Henry Hub, il calibre mieux le
risque (82 % de couverture pour 80 % visés, contre 74 % pour le naïf) mais ne prédit pas la
direction. Sur le stockage, la météo fait passer l'erreur de 30 à 18,6 Bcf (détail ci-dessous).

## Règles et limites

- Note hebdomadaire : chaque vendredi (lundi en rattrapage), `python -m boucle note` écrit
  `notes/hebdo/<date>_note_hebdo.md` à partir des prévisions et des scores, sans intervention ni
  opinion. Jamais réécrite. La vitrine affiche la dernière et les archives.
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
python -m boucle note               # note hebdo (vendredi)
python -m boucle backtest           # backtest walk-forward
python -m boucle garde --base <sha> # vérifie l'ajout seul dans previsions/
```

## Alerte du matin

`.github/workflows/alerte-matin.yml`, jours ouvrés à 10:00 UTC (11 h ou midi à Paris) : `python -m
boucle.controle` vérifie que la boucle du jour a réussi et que les prévisions dues sont sur main
(Henry Hub le jeudi, vendredi en rattrapage ; stockage de la semaine close du lundi au jeudi). En cas
de trou, le job échoue (mail GitHub) et une issue « Alerte du matin » est ouverte, puis fermée seule
au premier contrôle sans anomalie. Le contrôle ne lit que le dépôt et l'API Actions.

## Calibration sur la vitrine

Par cible et par horizon : couverture réelle des intervalles 50/80/90 % contre la visée, perte
quantile (≈ CRPS / 2) et skill, modèle contre naïf, fréquence des réalisations sous chaque quantile.
Verdict sur la couverture 80 % par plage binomiale à 90 %, affiché « trop tôt pour conclure » sous
30 prévisions notées.
