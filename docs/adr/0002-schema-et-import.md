# ADR 0002 — Schéma complet et import fichier

- **Statut** : accepté
- **Date** : 2026-12-26
- **Décideur** : Johan (propriétaire du produit), mise en œuvre : agent de développement

## Contexte

La semaine 1 doit poser le schéma PostgreSQL complet et l'import CSV/XLSX vers
une zone brute traçable, sans introduire les règles qualité (semaine 2) ni le
chargement métier idempotent (semaine 3).

## Décisions

### 1. Une migration unique `0002` réversible

La migration `0002` crée toutes les tables en une fois, avec contraintes,
clés étrangères et index. `downgrade()` supprime les tables dans l'ordre
inverse des dépendances. `upgrade head`, `downgrade base` puis `upgrade head`
sont vérifiés en local et en CI.

### 2. Traçabilité par `import_files` et `checksum_sha256`

Chaque fichier importé est identifié par son empreinte SHA-256 (unique). Un
fichier déjà présent n'est pas rechargé : l'import renvoie un statut
`duplicate` avec zéro ligne insérée. C'est la base de l'idempotence (F04, F10).

### 3. Zone brute, staging et rejets

- `raw_records` conserve chaque ligne valide telle quelle en `jsonb`, avec son
  numéro de ligne et son empreinte.
- `staged_records` est prête pour la normalisation typée (semaine 2).
- `rejected_records` conserve chaque rejet avec un code règle et un motif
  lisible.

### 4. Validation structurelle à l'import seulement

L'import contrôle l'extension (`.csv`, `.xlsx`), la taille (≤ 50 Mo), la
détection d'encodage, de séparateur et de feuille, la présence des colonnes
attendues et la forme des lignes (nombre de colonnes). Les règles métier Q1 à
Q10 restent en semaine 2.

### 5. Référentiels clients/produits en SCD2

`customers` et `products` portent `is_current`, `valid_from`, `valid_to` avec
un index unique partiel sur la clé métier courante.

## Conséquences

- Le schéma est prêt pour les semaines 2 à 4 sans nouvelle migration majeure.
- Les tests d'intégration demandent PostgreSQL migré ; ils sont ignorés
  proprement si la base n'est pas joignable.
