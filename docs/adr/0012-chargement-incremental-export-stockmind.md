# ADR 0012 — Chargement incrémental versionné et export StockMind-AI

## Statut

Accepté — V2, semaine 4.

## Contexte

Le chargement ignorait déjà une vente dont la clé métier et l'empreinte de
contenu n'avaient pas changé, et les clients/produits étaient historisés en
SCD2. Il manquait trois choses : un historique des changements de **vente**, une
option explicite de retraitement complet, et un export quotidien lisible par le
projet StockMind-AI sans accès direct à PostgreSQL.

## Décision

1. **Historique des ventes** : nouvelle table `sale_versions` (migration `0009`
   réversible). `sales` reste la version courante utilisée par l'API, l'UI et
   l'export. Une vente nouvelle crée la version 1. Un contenu modifié (checksum
   différent) ferme la version courante et crée la suivante. Un contenu
   identique ne crée aucune version, même avec `--full`. Les référentiels
   clients/produits gardent leur SCD2 existant.
2. **Option `--full`** (alias `--force`) : réapplique toutes les lignes stagées
   du run, même si leur empreinte est identique. Elle ne crée ni doublon ni
   nouvelle version SCD2 pour un contenu inchangé. Un fichier octet pour octet
   identique reste un doublon d'import : il n'est pas réimporté.
3. **Export StockMind-AI** (`app/exports/stockmind.py`) : photographie complète
   dans `exports/stockmind/AAAA-MM-JJ/` — `produits.csv`, `clients.csv`,
   `ventes.csv`, `synthese_produits.csv` et `manifest.json`. CSV UTF-8, virgule,
   `\n`, sans BOM. Le manifeste donne le nom, le nombre de lignes et l'empreinte
   SHA-256 de chaque fichier. L'export est en lecture seule.
4. **Déclenchement** : automatique à la fin d'un run planifié réussi
   (`DATAFLOW_STOCKMIND_EXPORT_*`), et manuel avec
   `dataflow export-stockmind <run_id>`. Un run non réussi est refusé avant
   toute écriture. Un export en échec est journalisé mais ne change pas le
   statut du run déjà terminé.
5. **Contrat** : `docs/stockmind_export.md` décrit colonnes, types et règles. Le
   dossier est remplacé en entier et l'export est déterministe pour un même état
   de base.

## Conséquences

- Chaque changement de vente est traçable sans casser les lectures existantes.
- Le mode `--full` est explicite et ne gonfle pas l'historique inutilement.
- StockMind-AI reçoit une photographie datée, vérifiable par empreintes, et ne
  dépend pas de la base DataFlow.
- Limite : l'export contient toutes les ventes, pas seulement celles du run. La
  date du dossier est celle de fin du run, pas l'heure d'exécution de l'export.
