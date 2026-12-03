# Prévisions publiées

Un fichier JSON par prévision, écrit par le bot GitHub Actions et jamais modifié ensuite.
Champs clés : `emise_le_utc`, `code_commit` (version du code), `derniere_observation`
(dernière donnée utilisée), la cible et sa date, puis les quantiles du modèle et du naïf.
Méthode et règles : [`boucle/README.md`](../boucle/README.md). Scores : [`scores/`](../scores/README.md).
