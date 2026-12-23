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

**Phase 0 terminée — socle technique uniquement.**

| Élément | État |
| --- | --- |
| Dépôt Git, licence MIT, `.gitignore`, `.env.example` | ✅ |
| Squelette FastAPI + endpoint de santé | ✅ |
| Configuration typée (Pydantic Settings) | ✅ |
| SQLAlchemy 2 + Alembic (migration `0001`) | ✅ |
| Docker Compose (PostgreSQL 16, service applicatif optionnel) | ✅ |
| CI GitHub Actions (ruff, mypy, pytest, Alembic) | ✅ |
| Jeu de démonstration `sales_dirty.csv` + fichier propre attendu | ✅ |
| Dictionnaire de données et ADR d'architecture | ✅ |
| Tests : santé, configuration, lecture du CSV | ✅ |

Le pipeline (import, règles qualité, chargement) démarre en semaine 1.
Voir [ROADMAP.md](ROADMAP.md).

---

## Structure du dépôt

```
dataflow-etl/
├── app/
│   ├── main.py              # Application FastAPI (create_app, montage des routeurs)
│   ├── config/              # Settings Pydantic (env + .env, préfixe DATAFLOW_)
│   ├── db/                  # Base déclarative, moteur et sessions SQLAlchemy
│   ├── models/              # Modèles SQLAlchemy (phase 0 : table technique)
│   ├── api/                 # Routeur versionné et routes HTTP
│   ├── extractors/          # Squelette — connecteurs CSV/XLSX/API (semaine 1)
│   ├── transform/           # Squelette — typage et normalisation (semaine 2)
│   ├── quality/             # Squelette — règles et rejets (semaine 2)
│   └── loaders/             # Squelette — chargement idempotent (semaine 3)
├── migrations/              # Environnement et versions Alembic
├── data/demo/               # Jeu de démonstration versionné (1 000 lignes)
├── docs/
│   ├── data_dictionary.md   # Dictionnaire de données et règles qualité
│   └── adr/0001-architecture.md
├── scripts/                 # Génération et audit du jeu de démonstration
├── tests/                   # pytest (santé API, config, CSV de démo)
├── .github/workflows/ci.yml # CI : lint, typage, migration, tests
├── docker-compose.yml       # PostgreSQL 16 + service applicatif optionnel
├── Dockerfile
├── alembic.ini
├── pyproject.toml           # Dépendances, ruff, mypy, pytest
└── .env.example
```

---

## Prérequis

- Python **3.12+**
- PostgreSQL **16+** (fourni par Docker Compose en développement)
- Docker et Docker Compose (recommandé pour la base)

---

## Démarrage rapide

### 1. Cloner et préparer l'environnement

```bash
git clone <url-du-depot> dataflow-etl
cd dataflow-etl

python -m venv .venv
source .venv/bin/activate          # Windows PowerShell : .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### 2. Configurer

```bash
cp .env.example .env               # Windows : copy .env.example .env
```

Sans changement, `.env` pointe vers la base Docker sur `localhost:5433`.
Ne jamais versionner `.env`.

### 3. Lancer PostgreSQL

```bash
docker compose up -d db
docker compose ps                  # vérifier l'état "healthy"
```

Base exposée sur le port **5433** pour ne pas entrer en conflit avec un
PostgreSQL local sur 5432. Les données sont conservées dans le volume
`dataflow_pgdata`.

### 4. Appliquer les migrations

```bash
alembic upgrade head
alembic current
```

### 5. Lancer l'API

```bash
uvicorn app.main:app --reload
```

- Santé : <http://localhost:8000/health> et <http://localhost:8000/api/v1/health>
- Documentation interactive : <http://localhost:8000/docs>

```bash
curl http://localhost:8000/health
# {"status":"ok","app":"DataFlow ETL","version":"0.1.0","environment":"local"}
```

### 6. Service applicatif dans Docker (optionnel)

```bash
docker compose --profile app up --build
```

L'API répond alors sur <http://localhost:8000> et parle à la base via le
réseau interne Compose (`db:5432`).

---

## Contrôles qualité du dépôt

```bash
ruff check .            # lint
ruff format --check .   # format
mypy                    # typage (app, scripts, tests)
pytest                  # tests
pytest --cov=app        # couverture
```

CI GitHub Actions : chaque `push` sur `main` et chaque pull request exécute
ruff, mypy, `alembic upgrade head` (puis retour en arrière et remontée sur un
PostgreSQL 16 de service) et pytest.

---

## Jeu de démonstration

`data/demo/sales_dirty.csv` contient **1 000 lignes** de ventes réalistes avec
des défauts volontaires : doublons, dates invalides ou vides, quantités
négatives ou nulles, prix négatifs, devises inconnues, clients inconnus et
formats de dates mélangés.

`data/demo/sales_clean.csv` est le fichier propre attendu (890 lignes) :
dates ISO 8601, devises normalisées, doublons et lignes critiques retirés.

```bash
python scripts/generate_demo_data.py   # régénère les deux fichiers (déterministe)
python scripts/audit_demo_data.py      # compte chaque défaut et vérifie le fichier propre
```

Le détail des défauts est documenté dans [data/demo/README.md](data/demo/README.md)
et le sens des colonnes dans [docs/data_dictionary.md](docs/data_dictionary.md).

---

## Documentation

- [ROADMAP.md](ROADMAP.md) — phases et jalons.
- [docs/data_dictionary.md](docs/data_dictionary.md) — source, colonnes, types,
  clés métier, règles qualité, cas métier.
- [docs/adr/0001-architecture.md](docs/adr/0001-architecture.md) — décisions
  d'architecture (FastAPI, PostgreSQL, séparation extraction/transformation/
  qualité/chargement, pandas).

---

## Style de code

- Modules courts, une responsabilité par package.
- Typage complet (mypy en mode `strict`).
- Erreurs et messages destinés à l'utilisateur en français ; noms de code et
  d'API en anglais quand ils sont exposés.
- Dates en UTC, stockage `timestamptz`.

## Licence

[MIT](LICENSE) © 2026 Johan
