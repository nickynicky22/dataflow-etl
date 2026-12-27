# DataFlow ETL

> Des fichiers et API hétérogènes vers une base fiable, contrôlée et rejouable, avec la preuve de chaque chiffre.

Plateforme de collecte, transformation, contrôle qualité et traçabilité des données.
DataFlow ETL lit des fichiers (CSV, XLSX) et des API REST, valide et nettoie les
lignes, rejette les lignes non conformes avec un motif lisible, puis charge le
résultat dans PostgreSQL de façon **transactionnelle, idempotente et traçable**.

Cas d'usage de démonstration : consolidation des ventes d'une PME à partir de
plusieurs sources hétérogènes, avec un jeu de données volontairement sale.

---

## État du projet

**Phases 0 et semaines 1 à 5 terminées (schéma, import, extraction API, transformation typée et qualité, chargement idempotent et SCD2, API de suivi, reprise de lot, lignée, logs JSON, CLI, écrans web, contrats de données et rapport qualité).**

| Élément | État |
| --- | --- |
| Dépôt Git, licence MIT, `.gitignore`, `.env.example` | ✅ |
| Squelette FastAPI + endpoint de santé (avec statut PostgreSQL) | ✅ |
| Configuration typée (Pydantic Settings) | ✅ |
| SQLAlchemy 2 + Alembic (migrations `0001` à `0005`) | ✅ |
| Docker Compose (PostgreSQL 16, service applicatif optionnel) | ✅ |
| CI GitHub Actions (ruff, mypy, pytest, Alembic) | ✅ |
| Jeu de démonstration `sales_dirty.csv` + fichier propre attendu | ✅ |
| Dictionnaire de données et ADR d'architecture | ✅ |
| Schéma PostgreSQL complet (sources, pipelines, runs, imports, raw, staging, rejets, clients/produits SCD2, ventes) | ✅ |
| Import CSV/XLSX : contrôles, détection colonnes/encodage/séparateur/feuille, rapport, checksum SHA-256 anti-doublon | ✅ |
| Extraction API REST paginée (page ou curseur), retry borné, `Retry-After`, checksum par page | ✅ |
| Transformation typée Pydantic (clients, produits, ventes), normalisation avant validation | ✅ |
| Règles qualité Q1 à Q10 (un module par règle), rejets motivés, avertissements | ✅ |
| Indicateurs qualité par run dans `pipeline_runs.quality_report`, transformation idempotente | ✅ |
| Chargement idempotent par clé métier, lots de 5 000, transaction par lot, `force_reprocess` | ✅ |
| Référentiels clients/produits en SCD2, rapport de chargement dans `pipeline_runs.load_report` | ✅ |
| API de suivi des runs : statut, volumes, logs synthétiques, erreurs CSV | ✅ |
| Reprise ciblée d'un lot en échec (sans doublon) et lignée simple vente → brut → run → fichier | ✅ |
| CLI `dataflow run`, `dataflow validate`, `dataflow history` (Windows sans `make`) | ✅ |
| Logs applicatifs JSON avec `correlation_id` propagé de la requête au run | ✅ |
| 5 écrans web MVP (vue d'ensemble, sources, pipeline, historique, détail du run), responsive sans dépendance lourde | ✅ |
| Contrats de données versionnés (clients, produits, ventes) et détection de dérive avec rapport clair | ✅ |
| Rapport qualité exportable en HTML (indicateurs, chargement, logs, lignée simple) | ✅ |
| Tests : santé, configuration, CSV, extraction CSV/XLSX/API, import, règles, transformation, chargement, API runs, reprise, lignée, CLI, logs, contrats, écrans, rapport et migration | ✅ |

Voir [ROADMAP.md](ROADMAP.md).

---

## Structure du dépôt

```
dataflow-etl/
├── app/
│   ├── main.py              # Application FastAPI (create_app, montage des routeurs)
│   ├── config/              # Settings Pydantic (env + .env, préfixe DATAFLOW_)
│   ├── db/                  # Base déclarative, moteur et sessions SQLAlchemy
│   ├── models/              # Modèles SQLAlchemy (système + schéma métier complet)
│   ├── api/                 # Routeur versionné et routes HTTP (dont runs, CSV, lignée)
│   ├── extractors/          # Lecture CSV/XLSX et import vers la zone brute
│   ├── transform/           # Typage Pydantic, normalisation, transformation typée (semaine 2)
│   ├── quality/             # Règles Q1 à Q10, rejets motivés, indicateurs (semaine 2)
│   ├── loaders/             # Chargement idempotent, SCD2 et reprise de lot (semaines 3-4)
│   ├── runs/                # Volumes, logs synthétiques, export CSV, lignée (semaine 4)
│   ├── cli.py               # CLI dataflow run / validate / history / contract
│   ├── logging_config.py    # Logs JSON et correlation_id (semaine 4)
│   ├── ui/                  # Écrans HTML du MVP : thème, gabarit, pages (semaine 5)
│   └── contracts/           # Contrats versionnés et détection de dérive (semaine 5)
├── contracts/               # Contrats de données JSON versionnés (clients, produits, ventes)
├── migrations/              # Environnement et versions Alembic (0001 à 0005)
├── data/demo/               # Jeu de démonstration versionné (1 000 lignes)
├── docs/
│   ├── data_dictionary.md   # Dictionnaire de données et règles qualité
│   └── adr/                 # ADR 0001 à 0007 (architecture, import, API, qualité, chargement, suivi, interface/contrats)
├── scripts/                 # Génération et audit du jeu de démonstration
├── tests/                   # pytest (santé, config, CSV, extraction, règles, transformation, chargement DB)
├── tests/fixtures/          # Petits fichiers d'exemple CSV et XLSX
├── .github/workflows/ci.yml # CI : lint, typage, migration, tests
├── docker-compose.yml       # PostgreSQL 16 + service applicatif optionnel
├── Dockerfile
├── alembic.ini
├── pyproject.toml           # Dépendances, ruff, mypy, pytest
└── .env.example
```

Le dépôt ne contient pas de `Makefile` : les scripts sont dans `scripts/` et les
outils s'appellent directement (voir les commandes ci-dessous).

---

## Prérequis

- Python **3.12+** (testé sur ce PC avec Python **3.14.6**)
- PostgreSQL **16+** (testé sur ce PC avec PostgreSQL **18.4** local sur 5432)
- Docker et Docker Compose (optionnel, base de développement sur 5433)

---

## Démarrage local sur ce PC (Windows)

Commandes exactes vérifiées sur ce PC, dans **Git Bash** à la racine du projet.

### 1. Environnement virtuel et dépendances

```bash
py -3.14 -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Équivalent PowerShell :

```powershell
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

### 2. Base PostgreSQL locale (port 5432)

La base `dataflow_etl` et l'utilisateur `dataflow` sont déjà créés sur ce PC.
Pour les recréer sur une autre machine, avec un superutilisateur PostgreSQL :

```bash
psql -U postgres -h 127.0.0.1 -p 5432 -d postgres -c "CREATE ROLE dataflow LOGIN PASSWORD 'dataflow_local';"
psql -U postgres -h 127.0.0.1 -p 5432 -d postgres -c "CREATE DATABASE dataflow_etl OWNER dataflow ENCODING 'UTF8';"
```

### 3. Fichier `.env` local

```bash
cp .env.example .env
```

Puis adapter la ligne de connexion dans `.env` (fichier ignoré par Git) :

```dotenv
DATAFLOW_DATABASE_URL=postgresql+psycopg://dataflow:dataflow_local@127.0.0.1:5432/dataflow_etl
```

Ne jamais versionner `.env` ni un mot de passe réel.

### 4. Migrations Alembic

```bash
python -m alembic upgrade head
python -m alembic current
```

Vérification de la réversibilité :

```bash
python -m alembic downgrade base
python -m alembic upgrade head
```

### 5. Lancer l'API

```bash
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Vérification :

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok","app":"DataFlow ETL","version":"0.1.0","environment":"local","database":"ok"}
curl http://127.0.0.1:8000/api/v1/health
```

- Santé : <http://127.0.0.1:8000/health> (champ `database` : `ok` ou `unavailable`)
- Documentation interactive : <http://127.0.0.1:8000/docs>

### 6. Qualité et tests

```bash
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/mypy.exe
.venv/Scripts/python.exe -m pytest
```

Les tests d'intégration PostgreSQL sont dans `tests/test_import_db.py`,
`tests/test_api_extractor_db.py`, `tests/test_transform_pipeline_db.py`,
`tests/test_loader_db.py`, `tests/test_runs_api_db.py`, `tests/test_resume_db.py`,
`tests/test_web_db.py` (écrans HTML et rapport qualité) et `tests/test_cli.py`,
ainsi que `tests/test_migration_db.py` (réversibilité `downgrade 0004` puis
`upgrade head`). Les contrats et la dérive sont couverts par
`tests/test_contracts.py` sans base de données. Ils utilisent la base de `.env` et sont
ignorés si la base n'est pas joignable ou pas migrée.
Après un `downgrade base`, relancer `alembic upgrade head` avant pytest.

Couverture des transformations et règles qualité :

```bash
.venv/Scripts/python.exe -m pytest -q --cov=app.transform --cov=app.quality --cov-report=term-missing
# 90 % sur app.transform et app.quality (objectif ≥ 85 %)
```

### 7. Docker Compose (base alternative sur 5433)

```bash
docker compose up -d db
docker compose ps
```

La base est alors exposée sur `localhost:5433` (image `postgres:16-alpine`).
Mettre `DATAFLOW_DATABASE_URL=postgresql+psycopg://dataflow:dataflow@localhost:5433/dataflow`
dans `.env` pour l'utiliser à la place du PostgreSQL local.

Service applicatif conteneurisé (optionnel) :

```bash
docker compose --profile app up --build
```

---

## Schéma PostgreSQL (migrations `0002` à `0005`)

| Table | Rôle |
| --- | --- |
| `data_sources` | Sources déclarées (nom unique) |
| `pipelines` | Pipelines rattachés à une source |
| `pipeline_runs` | Exécutions, volumes, erreurs, rapport qualité `quality_report`, rapport de chargement `load_report` (avec `failed_batches`), `correlation_id` et logs synthétiques `run_logs` (`jsonb`) |
| `import_files` | Fichiers importés, checksum SHA-256 unique, volumes du rapport |
| `raw_records` | Lignes brutes `jsonb` + checksum ligne, uniques par `(file_id, row_number)` |
| `rejected_records` | Rejets motivés : `rule_code`, `field_name`, `raw_value`, `reason`, `payload`, liens `run_id` et `raw_record_id` |
| `staged_records` | Lignes valides normalisées : `payload`, `entity_type`, `quality_warnings`, `run_id` |
| `customers`, `products` | Référentiels SCD2 (`version`, `is_current`, `valid_from`, `valid_to`), une seule version courante par clé |
| `sales` | Ventes consolidées, clé métier `business_key` unique, empreinte `row_checksum`, lien de lignée `staged_record_id`, index obligatoires |

---

## Import CSV/XLSX (semaine 1)

```python
from app.db.session import get_session_factory
from app.extractors import import_file

session = get_session_factory()()
rapport = import_file("data/demo/sales_dirty.csv", session)
print(rapport.to_dict())
# rows_read, rows_inserted, rows_rejected, rejections, checksum_sha256, status...
session.close()
```

- Extensions acceptées : `.csv` et `.xlsx`, taille maximale 50 Mo.
- Détection automatique de l'encodage CSV, du séparateur et de la feuille XLSX.
- Contrôle des colonnes attendues (dictionnaire de données) et de la forme des
  lignes ; les lignes mal formées sont rejetées avec un motif lisible.
- Un fichier déjà importé (même checksum SHA-256) renvoie le statut `duplicate`
  et n'insère aucune nouvelle ligne.

---

## Extraction API REST (semaine 1, F03)

L'extracteur `app/extractors/api_extractor.py` lit une API paginée, avec un
retry borné sur erreurs réseau, HTTP 429 et 5xx (jamais sur les autres 4xx)
et respect de l'en-tête `Retry-After` quand il est présent.

### Configuration par variables d'environnement

Aucun secret en dur : le jeton est un `SecretStr` sans valeur par défaut.

```dotenv
DATAFLOW_API_BASE_URL=https://api.exemple.local
DATAFLOW_API_TOKEN=                 # jeton local, jamais versionné
DATAFLOW_API_AUTH_HEADER=Authorization
DATAFLOW_API_AUTH_SCHEME=Bearer
DATAFLOW_API_TIMEOUT_SECONDS=10
DATAFLOW_API_MAX_PAGES=100
DATAFLOW_API_MAX_ATTEMPTS=4
DATAFLOW_API_RETRY_BASE_DELAY=0.5
```

### Utilisation

```python
from app.config import get_settings
from app.db.session import get_session_factory
from app.extractors import api_config_from_settings, extract_api

config = api_config_from_settings(
    get_settings(),
    endpoint="/ventes",
    params={"statut": "valide"},
    pagination="page",  # ou "cursor"
    page_size=100,
    items_key=None,  # détection auto : data, items, results, records
)
session = get_session_factory()()
rapport = extract_api(config, session, run_id=mon_run_id)
print(rapport.to_dict())
session.close()
```

- Pagination `page` : paramètres `page` et `page_size`. Arrêt sur page vide,
  page incomplète ou `max_pages`.
- Pagination `cursor` : paramètre `cursor` et clé de réponse `next_cursor`
  (chemin pointé accepté, ex. `meta.next_cursor`). Arrêt sur page vide, curseur
  absent, curseur inchangé ou `max_pages`.
- Retry borné : `max_attempts` essais, temporisation croissante, ou
  `Retry-After` (secondes ou date HTTP) plafonné par `max_retry_after`.
- Chaque page non vide crée un `import_file` rattaché au `pipeline_run` avec un
  checksum SHA-256 par page. Une page déjà vue est ignorée (`duplicate`).
- Le run reçoit `rows_read`, `rows_inserted`, le statut `success` ou `failed`
  et le message d'erreur en cas d'échec.
- Journalisation : page lue, lignes, essais, checksum et raison d'arrêt.

---

## Transformation typée et qualité (semaine 2)

```python
from app.db.session import get_session_factory
from app.transform.pipeline import transformer_run

session = get_session_factory()()
rapport = transformer_run(session, run_id=mon_run_id)
print(rapport.to_dict())
# rows_read, rows_valid, rows_rejected, rows_skipped, indicators, errors
print(rapport.indicators.to_dict())
session.close()
```

- **Modèles Pydantic stricts** (`app/transform/models.py`) : `ClientNormalise`,
  `ProduitNormalise`, `SaleNormalise` (types, dates, `Decimal`, longueurs,
  énumérations, champs supplémentaires interdits, `amount` calculé).
- **Normalisation avant validation** (`app/transform/normalisation.py`) :
  espaces et espaces insécables, casse des e-mails + empreinte SHA-256, dates
  ISO et FR (`AAAA-MM-JJ`, `JJ/MM/AAAA`), séparateurs de milliers et virgule
  décimale, devises en majuscules.
- **Flux** : une ligne brute valide crée un `staged_records` (`entity_type="sale"`,
  payload normalisé avec client et produit dérivés) ; une ligne invalide crée un
  `rejected_records` par règle bloquante en échec, avec `rule_code`, `field_name`,
  `raw_value` et `reason`. Les avertissements restent sur la ligne stagée dans
  `quality_warnings`.
- **Règles Q1 à Q10** (`app/quality/rules/`, un module par règle) :

| Code | Règle | Sévérité | Champ |
| --- | --- | --- | --- |
| Q1 | `transaction_id` renseigné et unique par source | bloquante | `transaction_id` |
| Q2 | `sale_date` renseignée | bloquante | `sale_date` |
| Q3 | `sale_date` analysable et réelle | bloquante | `sale_date` |
| Q4 | `quantity` entier strictement positif | bloquante | `quantity` |
| Q5 | `unit_price` positif ou nul | bloquante | `unit_price` |
| Q6 | `currency` dans le référentiel | bloquante | `currency` |
| Q7 | `customer_key` dans le référentiel | bloquante | `customer_key` |
| Q8 | `product_key` dans le référentiel | bloquante | `product_key` |
| Q9 | format de date non ISO (normalisé, ligne conservée) | avertissement | `sale_date` |
| Q10 | devise non normalisée (casse, espaces) | avertissement | `currency` |

- **Indicateurs qualité** (`app/quality/indicateurs.py`) : lignes lues, valides,
  rejetées, taux de rejet global, par règle et par champ, décompte des
  avertissements. Ils sont enregistrés dans `pipeline_runs.quality_report` ;
  aucun nouvel endpoint public n'est ajouté.
- **Rejouabilité** : relancer `transformer_run` sur le même run ignore les
  lignes déjà stagées ou rejetées (`rows_skipped`) et ne crée aucun doublon.
- **Migration `0003`** : ajoute `field_name`, `raw_value`, `run_id`,
  `raw_record_id` à `rejected_records`, `run_id`, `entity_type`,
  `quality_warnings` à `staged_records`, et `quality_report` à `pipeline_runs`.
  Migration réversible (`downgrade base` puis `upgrade head` vérifiés).
- **Jeu de démonstration** : la transformation de `sales_dirty.csv` produit
  890 lignes stagées, 110 lignes rejetées (Q1 : 27, Q2 : 15, Q3 : 12,
  Q4 : 18, Q5 : 6, Q6 : 14, Q7 : 18) et 110 avertissements (Q9 : 70, Q10 : 40).

---

## Chargement idempotent et SCD2 (semaine 3)

```python
from app.db.session import get_session_factory
from app.loaders import charger_run

session = get_session_factory()()
rapport = charger_run(session, run_id=mon_run_id)
print(rapport.to_dict())
# rows_loaded, rows_inserted, rows_updated, rows_unchanged,
# customer_versions_created, product_versions_created, scd2_versions_created,
# batches_processed, force_reprocess, errors
session.close()
```

- **Lots et transactions** : les lignes valides de `staged_records` sont lues
  par lots de 5 000 (`batch_size` paramétrable) et chaque lot est validé dans
  sa propre transaction. Un lot en échec est annulé sans perdre les lots déjà
  validés ; le run passe au statut `failed` avec le message d'erreur.
- **Upsert des ventes** : clé métier stable `source_id:transaction_id`
  (`sales.business_key`, contrainte unique en base) et empreinte SHA-256 de la
  ligne normalisée (`sales.row_checksum`). Même clé + même empreinte = aucun
  rechargement (`rows_unchanged`). Une empreinte différente met à jour la ligne
  (`rows_updated`), une clé absente l'insère (`rows_inserted`).
- **`force_reprocess`** : quand le run porte ce drapeau, les lignes déjà
  présentes sont rechargées et comptées mises à jour, sans créer de doublon.
- **SCD2 clients et produits** : `version`, `is_current`, `valid_from`,
  `valid_to`. Un attribut modifié ferme l'ancienne version
  (`is_current=false`, `valid_to` renseigné) et crée une version incrémentée.
  Revenir à une valeur antérieure crée une nouvelle version. La contrainte
  partielle unique `(clé, is_current)` interdit deux versions courantes.
- **Rapport du run** : `pipeline_runs.load_report` contient lignes chargées,
  insérées, mises à jour, inchangées et versions SCD2 créées. Aucun nouvel
  endpoint public n'est ajouté.
- **Migration `0004`** : ajoute `sales.row_checksum`, `customers.version`,
  `products.version` (unicité clé/version, renumérotation des lignes
  existantes) et `pipeline_runs.load_report`. Réversible
  (`downgrade 0003` puis `upgrade head` vérifiés).

---

## Suivi des runs, reprise, lignée, logs JSON et CLI (semaine 4)

### API de suivi (préfixe `/api/v1`)

| Méthode | Route | Rôle |
| --- | --- | --- |
| `GET` | `/runs` | Liste des runs (filtre `status`, `limit`), statut et volumes |
| `GET` | `/runs/{run_id}` | Détail : volumes (lues, valides, rejetées, chargées), rapports, lots en échec, logs synthétiques |
| `GET` | `/runs/{run_id}/logs` | Logs synthétiques horodatés du run |
| `GET` | `/runs/{run_id}/errors.csv` | Export CSV des rejets (règle, champ, valeur brute, motif, payload) |
| `POST` | `/runs/{run_id}/resume` | Reprend uniquement les lots en échec ; `409` s'il n'y en a aucun |
| `GET` | `/sales/{business_key}/lineage` | Lignée : vente → ligne stagée → brut → run → fichier source |

### Reprise ciblée d'un lot en échec

`charger_run` enregistre les lots en échec dans `load_report.failed_batches`
(numéro de lot, identifiants de lignes stagées, erreur). `reprendre_lots`
(ou `POST /api/v1/runs/{id}/resume`) rejoue **seulement** ces lots, chacun dans
sa transaction, avec l'upsert idempotent : aucun doublon, aucun rejeu des lots
déjà validés. Le rapport de chargement est cumulatif.

### Logs JSON et `correlation_id`

- Chaque requête HTTP lit l'en-tête `X-Correlation-ID` (ou en génère un) et le
  renvoie dans la réponse. Le même identifiant est posé dans une `ContextVar`
  et apparaît dans chaque ligne de log JSON (`timestamp`, `level`, `logger`,
  `message`, `correlation_id`, champs utiles).
- Le `correlation_id` est enregistré sur le run (`pipeline_runs.correlation_id`)
  et repris dans chaque entrée de `run_logs` (création, import, extraction,
  transformation, chargement par lot, reprise).
- La CLI pose un `correlation_id` (option `--correlation-id` ou généré) et écrit
  ses logs JSON sur `stderr` pour garder une sortie standard exploitable.

### CLI `dataflow` (Windows sans `make`)

Le point d'entrée est installé avec le paquet (`pip install -e ".[dev]"`) :

```bash
.venv/Scripts/dataflow.exe validate data/demo/sales_dirty.csv
.venv/Scripts/dataflow.exe run data/demo/sales_dirty.csv --pipeline demo --source demo-source --correlation-id demo-1
.venv/Scripts/dataflow.exe history --limit 20
.venv/Scripts/dataflow.exe --log-level WARNING history --status success --json
```

Équivalent sans script installé : `.venv/Scripts/python.exe -m app.cli ...`.

- `validate` lit un CSV/XLSX et applique les règles Q1 à Q10 et la validation
  typée sans écrire en base (sur le jeu de démonstration : 1 000 lues,
  890 valides, 110 rejetées, 110 avertissements).
- `run` crée source/pipeline/run si besoin, importe, transforme et charge, puis
  affiche un bilan JSON. Code de sortie `0` si succès, `1` sinon.
- `history` affine l'historique des runs en tableau lisible ou en JSON.

### Migration `0005`

Ajoute `pipeline_runs.correlation_id` et `pipeline_runs.run_logs` (`jsonb`),
ainsi que `sales.staged_record_id` (clé étrangère vers `staged_records`,
`ON DELETE SET NULL`) et les index associés. Elle est réversible et testée en
`downgrade 0004` puis `upgrade head` (`tests/test_migration_db.py`).

---

## Interface web, contrats de données et rapport qualité (semaine 5)

### Écrans du MVP (HTML serveur, sans dépendance nouvelle)

| Route | Écran | Contenu |
| --- | --- | --- |
| `GET /ui` | Vue d'ensemble | Compteurs (sources, pipelines, runs, fichiers, ventes), répartition des statuts, 5 derniers runs |
| `GET /ui/sources` | Sources | Sources déclarées, pipelines rattachés, runs, fichiers, dernier run |
| `GET /ui/pipeline` | Pipeline | Étapes du pipeline, pipelines et dernier run avec volumes, règles Q1 à Q10 |
| `GET /ui/runs` | Historique des runs | 100 derniers runs, filtre `?status=success|failed|partial|running|pending` |
| `GET /ui/runs/{id}` | Détail d'un run | Volumes, indicateurs qualité par règle et par champ, chargement, logs, liens CSV et rapport |

Les pages sont générées dans `app/ui/` et réutilisent les fonctions et modèles de
l'API (`lister_runs`, `detail_run`) sans dupliquer la logique. Le rendu est
sobre, lisible sur mobile (balise `viewport`, tableaux défilables) et échappe
toute valeur insérée.

### Contrats de données versionnés et détection de dérive (F14)

Un contrat JSON par entité dans `contracts/` (`clients.v1.json`,
`produits.v1.json`, `ventes.v1.json`) décrit les champs, types, caractère
obligatoire, motifs, domaines, bornes, longueurs, formats de date et règles
métier associées.

```bash
.venv/Scripts/dataflow.exe contract ventes data/demo/sales_dirty.csv
.venv/Scripts/dataflow.exe contract contracts/ventes.v1.json data/demo/sales_clean.csv --json
```

- Le code de sortie vaut `0` si aucune dérive n'est détectée, `1` sinon.
- Le rapport liste chaque écart : catégorie (`champ_manquant`,
  `champ_inattendu`, `valeur_obligatoire_manquante`, `type_invalide`,
  `format_invalide`, `domaine_invalide`, `longueur_invalide`, `borne_invalide`),
  champ, gravité, nombre d'occurrences et jusqu'à 5 exemples.
- Utilisable en Python : `charger_contrat("ventes")` et
  `detecter_derive_fichier(contrat, chemin)` dans `app.contracts`.

### Rapport qualité exportable

`GET /api/v1/runs/{run_id}/report.html` télécharge un rapport HTML autonome et
imprimable : volumes, taux de rejet, rejets par règle et par champ,
avertissements, rapport de chargement, logs du run et lignée simple des ventes
chargées (vente → ligne stagée → brut → fichier source, limitée aux 25
premières). Le bouton est présent sur l'écran de détail du run.

Aucun changement de schéma n'est nécessaire en semaine 5 : la migration `0005`
reste `head`.

---

## Jeu de démonstration

`data/demo/sales_dirty.csv` contient **1 000 lignes** de ventes réalistes avec
des défauts volontaires : doublons, dates invalides ou vides, quantités
négatives ou nulles, prix négatifs, devises inconnues, clients inconnus et
formats de dates mélangés.

`data/demo/sales_clean.csv` est le fichier propre attendu (890 lignes) :
dates ISO 8601, devises normalisées, doublons et lignes critiques retirés.

```bash
.venv/Scripts/python.exe scripts/generate_demo_data.py   # régénère les deux fichiers
.venv/Scripts/python.exe scripts/audit_demo_data.py      # compte chaque défaut
```

---

## Documentation

- [ROADMAP.md](ROADMAP.md) — phases et jalons.
- [docs/data_dictionary.md](docs/data_dictionary.md) — source, colonnes, types,
  clés métier, règles qualité, cas métier.
- [docs/adr/0001-architecture.md](docs/adr/0001-architecture.md) — décisions
  d'architecture.
- [docs/adr/0002-schema-et-import.md](docs/adr/0002-schema-et-import.md) —
  schéma complet et import fichier.
- [docs/adr/0003-extracteur-api.md](docs/adr/0003-extracteur-api.md) —
  extracteur API REST paginée.
- [docs/adr/0004-transformation-et-qualite.md](docs/adr/0004-transformation-et-qualite.md) —
  transformation typée, règles Q1 à Q10, rejets motivés et indicateurs.
- [docs/adr/0005-chargement-idempotent-scd2.md](docs/adr/0005-chargement-idempotent-scd2.md) —
  chargement idempotent par clé métier + empreinte, lots transactionnels et
  historisation SCD2 des référentiels.
- [docs/adr/0006-api-suivi-cli-lignee.md](docs/adr/0006-api-suivi-cli-lignee.md) —
  API de suivi des runs, reprise ciblée des lots en échec, lignée simple, logs
  JSON avec `correlation_id` et CLI `dataflow`.
- [docs/adr/0007-interface-contrats-rapport.md](docs/adr/0007-interface-contrats-rapport.md) —
  écrans HTML du MVP, contrats de données versionnés avec détection de dérive
  et rapport qualité exportable avec lignée simple.

---

## Style de code

- Modules courts, une responsabilité par package.
- Typage complet (mypy en mode `strict`).
- Erreurs et messages destinés à l'utilisateur en français ; noms de code et
  d'API en anglais quand ils sont exposés.
- Dates en UTC, stockage `timestamptz`.

## Licence

[MIT](LICENSE) © 2026 Johan
