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

**Phase 0 terminée et semaine 1 en cours (schéma + import CSV/XLSX + zone brute).**

| Élément | État |
| --- | --- |
| Dépôt Git, licence MIT, `.gitignore`, `.env.example` | ✅ |
| Squelette FastAPI + endpoint de santé (avec statut PostgreSQL) | ✅ |
| Configuration typée (Pydantic Settings) | ✅ |
| SQLAlchemy 2 + Alembic (migrations `0001` et `0002`) | ✅ |
| Docker Compose (PostgreSQL 16, service applicatif optionnel) | ✅ |
| CI GitHub Actions (ruff, mypy, pytest, Alembic) | ✅ |
| Jeu de démonstration `sales_dirty.csv` + fichier propre attendu | ✅ |
| Dictionnaire de données et ADR d'architecture | ✅ |
| Schéma PostgreSQL complet (sources, pipelines, runs, imports, raw, staging, rejets, clients/produits SCD2, ventes) | ✅ |
| Import CSV/XLSX : contrôles, détection colonnes/encodage/séparateur/feuille, rapport, checksum SHA-256 anti-doublon | ✅ |
| Extraction API REST paginée (page ou curseur), retry borné, `Retry-After`, checksum par page | ✅ |
| Tests : santé, configuration, CSV, extraction CSV/XLSX/API, import PostgreSQL | ✅ |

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
│   ├── api/                 # Routeur versionné et routes HTTP
│   ├── extractors/          # Lecture CSV/XLSX et import vers la zone brute
│   ├── transform/           # Squelette — typage et normalisation (semaine 2)
│   ├── quality/             # Squelette — règles et rejets (semaine 2)
│   └── loaders/             # Squelette — chargement idempotent (semaine 3)
├── migrations/              # Environnement et versions Alembic (0001, 0002)
├── data/demo/               # Jeu de démonstration versionné (1 000 lignes)
├── docs/
│   ├── data_dictionary.md   # Dictionnaire de données et règles qualité
│   └── adr/                 # ADR 0001 (architecture), 0002 (schéma et import)
├── scripts/                 # Génération et audit du jeu de démonstration
├── tests/                   # pytest (santé, config, CSV, extraction, import DB)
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

Les tests d'intégration PostgreSQL sont dans `tests/test_import_db.py`. Ils
utilisent la base de `.env` et sont ignorés si la base n'est pas joignable.
Après un `downgrade base`, relancer `alembic upgrade head` avant pytest.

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

## Schéma PostgreSQL (migration `0002`)

| Table | Rôle |
| --- | --- |
| `data_sources` | Sources déclarées (nom unique) |
| `pipelines` | Pipelines rattachés à une source |
| `pipeline_runs` | Exécutions, volumes et erreurs |
| `import_files` | Fichiers importés, checksum SHA-256 unique, volumes du rapport |
| `raw_records` | Lignes brutes `jsonb` + checksum ligne, uniques par `(file_id, row_number)` |
| `rejected_records` | Rejets motivés (code règle, raison, payload) |
| `staged_records` | Zone de staging pour la semaine 2 |
| `customers`, `products` | Référentiels SCD2 (`is_current`, `valid_from`, `valid_to`) |
| `sales` | Ventes consolidées, clé métier unique, index obligatoires |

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

---

## Style de code

- Modules courts, une responsabilité par package.
- Typage complet (mypy en mode `strict`).
- Erreurs et messages destinés à l'utilisateur en français ; noms de code et
  d'API en anglais quand ils sont exposés.
- Dates en UTC, stockage `timestamptz`.

## Licence

[MIT](LICENSE) © 2026 Johan
