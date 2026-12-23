# ADR 0001 — Architecture du socle

- **Statut** : accepté
- **Date** : 2026-12-22
- **Décideur** : Johan (propriétaire du produit), mise en œuvre : agent de développement

## Contexte

DataFlow ETL doit collecter des sources hétérogènes (CSV, XLSX, API REST),
contrôler la qualité, charger dans PostgreSQL de façon traçable et idempotente,
puis exposer les résultats à une interface et à d'autres projets
(StockMind-AI, CreditRisk). Le socle doit être posé en phase 0, avant les
fonctionnalités du pipeline.

## Décisions

### 1. FastAPI pour l'API

FastAPI apporte le typage Pydantic, la validation automatique, une
documentation OpenAPI générée et l'exécution asynchrone nécessaire aux appels
d'API externes. Il remplace Flask ou Django, plus lourds pour un service
d'API seul. Conséquence : la version de l'API est portée par le préfixe
`/api/v1`, et `/health` reste exposé à la racine pour les sondes.

### 2. PostgreSQL 16 comme base unique

Transactions réelles, contraintes d'unicité sur la clé métier, `jsonb` pour les
payloads bruts et index partiels sont nécessaires à l'idempotence et à la
lignée. PostgreSQL est fourni par Docker Compose sur le port **5433** (volume
dédié) pour ne pas gêner une installation locale. Aucune dépendance à un
service cloud n'est introduite à ce stade.

### 3. Séparation extraction / transformation / qualité / chargement

Quatre packages distincts (`app/extractors`, `app/transform`, `app/quality`,
`app/loaders`) suivent le flux du cahier des charges : extraction → zone brute
→ transformation typée → règles qualité → rejets ou chargement. Cette
séparation permet de tester chaque étape isolément, de rejouer une étape sans
les autres et d'ajouter un connecteur sans toucher au chargement. En phase 0,
ces packages sont volontairement vides.

### 4. Pandas pour la manipulation tabulaire

Pandas est déjà l'outil de référence pour lire CSV/XLSX et nettoyer des
colonnes (dates, nombres, devises) avec un code court et lisible. Il reste
limité à la transformation par lots ; l'accès base passe par SQLAlchemy 2 et
`psycopg` 3, jamais par Pandas. Conséquence acceptée : la mémoire croît avec le
lot, d'où un chargement par lots de 5 000 lignes.

### 5. SQLAlchemy 2 + Alembic dès la phase 0

Le schéma est versionné dès le premier jour. Alembic lit l'URL de connexion
depuis `DATAFLOW_DATABASE_URL` (aucun secret dans `alembic.ini`) et applique une
première migration minimale (`app_metadata`) qui valide la chaîne en CI. Le
schéma métier complet arrive en semaine 1.

### 6. Migration minimale plutôt que schéma complet en phase 0

La phase 0 doit prouver que la chaîne technique fonctionne, pas figer un modèle
de données non encore validé. Une seule table technique est créée. Avantage :
la CI vérifie `upgrade`/`downgrade` sans dépendre d'un modèle instable.

### 7. Configuration par variables d'environnement

Pydantic Settings charge `.env` en local et les variables `DATAFLOW_*` en CI et
en production. `.env` est ignoré par Git, `.env.example` documente les clés sans
secret. Aucune valeur sensible n'a de défaut en production.

### 8. Intégration continue des le départ

Chaque push sur `main` et chaque pull request exécutent ruff, mypy, les
migrations Alembic sur un PostgreSQL 16 de service, puis pytest. Une CI verte
est la condition d'entrée de chaque semaine suivante.

## Conséquences

- Positive : étapes testables indépendamment, base unique transactionnelle,
  documentation d'API gratuite, dépôt immédiatement démontrable.
- Négative : Pandas impose des lots bornés ; PostgreSQL est requis pour les
  tests d'intégration (les tests de la phase 0 n'en dépendent pas).
- À revoir : ajout d'APScheduler (V2), de métriques Prometheus (V2) et d'un
  chargement incrémental (V3). Ces choix seront documentés par de nouveaux ADR.
