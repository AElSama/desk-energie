# Consignes pour Claude (dépôt public du desk)

- Réponds en français, tutoiement, concret.
- Ce dépôt est public : il ne contient que ce qui prouve (prévisions, scores, notes, valorisations,
  séries dérivées, statistiques de discipline). Jamais de position, de P&L, de prix bruts EEX/EPEX/ICE/CME,
  ni de jeton. En cas de doute, ça va dans desk-prive.
- Respecte `CONVENTIONS.md` (dates ISO, unité dans le nom de colonne, codes produits, fichiers publiés
  jamais modifiés).
- Toute valorisation publiée a un `validation.md` contre un cas à solution connue.
- Rien ici n'est un conseil d'investissement : pas de signal d'achat ou de vente.
- Lance `python outils/garde_fou.py --mode public` et `pytest -q` avant de proposer un commit.
- Signale les résultats trop beaux pour être vrais, vérifie avant d'affirmer.
