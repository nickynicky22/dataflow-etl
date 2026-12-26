# ADR 0003 — Extracteur API REST paginée

- **Statut** : accepté
- **Date** : 2026-12-26
- **Décideur** : Johan (propriétaire du produit), mise en œuvre : agent de développement

## Contexte

La semaine 1 prévoit l'extraction d'API REST paginées avec retry borné (F03),
en réutilisant la zone brute et la traçabilité déjà posées pour les fichiers.

## Décisions

### 1. Client `httpx2` avec transport injectable

L'extracteur utilise `httpx2` (déjà présent pour les tests FastAPI) et accepte
un client `httpx.Client` en paramètre. Les tests branchant un
`httpx.MockTransport` ne demandent aucun serveur réseau.

### 2. Pagination `page` ou `curseur` avec garde-fous

- Mode `page` : paramètres `page` et `page_size`, arrêt sur page vide, page
  incomplète ou `max_pages`.
- Mode `curseur` : arrêt sur page vide, curseur absent, curseur inchangé ou
  `max_pages`.
- `items_key` et `next_cursor_key` acceptent un chemin pointé
  (`meta.next_cursor`).

### 3. Retry borné

Nouvel essai uniquement sur erreur réseau, HTTP 429 et HTTP 5xx, dans la
limite de `max_attempts`. Temporisation croissante (`base * 2^(n-1)`), ou
`Retry-After` quand il est présent (plafonné par `max_retry_after`). Les
autres 4xx échouent immédiatement (`ApiHttpError`).

### 4. Authentification par configuration

Les en-têtes d'authentification sont construits depuis `Settings` :
`DATAFLOW_API_BASE_URL`, `DATAFLOW_API_TOKEN` (type `SecretStr`, sans valeur
par défaut), `DATAFLOW_API_AUTH_HEADER` et `DATAFLOW_API_AUTH_SCHEME`. Aucun
secret n'est codé en dur ni journalisé.

### 5. Une page = un `import_file`

Chaque page non vide crée un `import_file` (`extension="json"`) rattaché au
`pipeline_run` avec un checksum SHA-256 du contenu de la page. Une page déjà
vue est ignorée (statut `duplicate`), comme pour les fichiers. Les items sont
stockés dans `raw_records` et le run est mis à jour (volumes, statut
`success` ou `failed`).

## Conséquences

- Le socle brut accepte maintenant fichiers et API sans changement de schéma.
- Les tests unitaires couvrent pagination et retry sans réseau ; un test
  d'intégration vérifie la persistance sur PostgreSQL migré.
