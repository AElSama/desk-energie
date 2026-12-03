# Book valorisation

Une valorisation par mois d'un actif ou contrat réel (stockage, hydro, batterie, centrale gaz, PPA, swing),
avec le moteur de switching optimal.

Chaque valorisation est un dossier `AAAA-MM_sujet/` contenant :

- `note.md` : 4 pages maximum. Actif et hypothèses, valeur intrinsèque, valeur extrinsèque, couverture
  (deltas en MWh par échéance), limites, sources.
- `notebook.ipynb` : reproduit tous les chiffres de la note.
- `validation.md` : le cas à solution connue contre lequel le moteur a été vérifié **avant** publication,
  avec l'écart obtenu. Pas de validation, pas de publication.

Les courbes forward utilisées sont citées, pas republiées : seuls les résultats dérivés apparaissent.
