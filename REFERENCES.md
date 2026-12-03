# Références

Bibliographie de travail du desk. Chaque entrée indique la brique du desk qu'elle éclaire.
Pour ajouter une référence : la placer dans la section du thème (ou en créer une), au format
`Auteurs (année). *Titre*. Revue ou éditeur. Lien stable.` suivi d'une ligne « Pour le desk ».

## Marchés et modèles énergie

- **Geman, H.** (2005). *Commodities and Commodity Derivatives: Modeling and Pricing for Agriculturals,
  Metals and Energy*. Wiley Finance. ISBN 978-0-470-01218-5.
  Pour le desk : socle sur le fonctionnement des marchés de commodities et leurs dérivés.
- **Eydeland, A. et Wolyniec, K.** (2003). *Energy and Power Risk Management: New Developments in
  Modeling, Pricing, and Hedging*. Wiley Finance. ISBN 978-0-471-10400-1.
  Pour le desk : point de vue de praticien sur la valorisation, la couverture et le risque d'un book énergie.
- **Schwartz, E. et Smith, J. E.** (2000). Short-Term Variations and Long-Term Dynamics in Commodity
  Prices. *Management Science*, 46(7), 893–911. [doi:10.1287/mnsc.46.7.893.12034](https://doi.org/10.1287/mnsc.46.7.893.12034)
  Pour le desk : modèle à deux facteurs (court et long terme), extension du log-OU à un facteur
  utilisé par le moteur de valorisation.

## Stockage de gaz

- **Boogert, A. et de Jong, C.** (2008). Gas Storage Valuation Using a Monte Carlo Method.
  *The Journal of Derivatives*, 15(3), 81–98. Version de travail : [Birkbeck, BWPEF 0704](https://ideas.repec.org/p/bbk/bbkefp/0704.html)
  Pour le desk : référence des praticiens pour la valorisation du stockage par Longstaff-Schwartz (LSMC),
  point de comparaison du [moteur de switching optimal](https://github.com/AElSama/gas-storage-optimal-switching).

## Prévision et notation

- **Hyndman, R. J. et Athanasopoulos, G.** (2021). *Forecasting: Principles and Practice*, 3e éd. OTexts.
  Libre accès : [otexts.com/fpp3](https://otexts.com/fpp3/)
  Pour le desk : méthodes de prévision et références naïves utilisées par la boucle de prévisions.
- **Gneiting, T. et Raftery, A. E.** (2007). Strictly Proper Scoring Rules, Prediction, and Estimation.
  *Journal of the American Statistical Association*, 102(477), 359–378. [doi:10.1198/016214506000001437](https://doi.org/10.1198/016214506000001437)
  Pour le desk : fondement de la notation des prévisions (perte quantile, CRPS, dont la perte quantile
  moyenne sur plusieurs niveaux est une approximation).

## Pièges du backtest

- **Bailey, D. H. et López de Prado, M.** (2014). The Deflated Sharpe Ratio: Correcting for Selection Bias,
  Backtest Overfitting, and Non-Normality. *The Journal of Portfolio Management*, 40(5), 94–107.
  Version de travail : [SSRN 2460551](https://papers.ssrn.com/abstract=2460551)
  Pour le desk : corriger un Sharpe du nombre d'essais ; raison pour laquelle seuls les résultats
  horodatés font foi.
- **Bailey, D. H., Borwein, J., López de Prado, M. et Zhu, Q. J.** (2017). The Probability of Backtest
  Overfitting. *Journal of Computational Finance*, 20(4), 39–69. Version de travail : [SSRN 2326253](https://papers.ssrn.com/abstract=2326253)
  Pour le desk : mesurer le risque de surapprentissage quand un modèle est choisi parmi plusieurs backtests.

## Lecture de marché (hebdomadaire, gratuit)

- **U.S. Energy Information Administration.** *Natural Gas Weekly Update*. [eia.gov/naturalgas/weekly](https://www.eia.gov/naturalgas/weekly/)
  Pour le desk : contexte de la semaine pour les prévisions Henry Hub et stockage US.
- **U.S. Energy Information Administration.** *Short-Term Energy Outlook* (mensuel). [eia.gov/outlooks/steo](https://www.eia.gov/outlooks/steo/)
  Pour le desk : prévision publique de référence à confronter aux prévisions du desk.
