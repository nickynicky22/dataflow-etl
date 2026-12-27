# DataFlow ETL

> **Des fichiers et API hétérogènes vers une base fiable, contrôlée et rejouable, avec la preuve de chaque chiffre.**

Plateforme de collecte, transformation, contrôle qualité et traçabilité des données,
construite avec **Python 3.14, FastAPI, SQLAlchemy 2, PostgreSQL 18 et Alembic**.
DataFlow ETL lit des fichiers CSV/XLSX et des API REST, normalise et type les lignes,
rejette les lignes non conformes avec un motif lisible (règles Q1 à Q10), puis charge
le résultat dans PostgreSQL de façon **transactionnelle, idempotente et traçable**.

Cas d'usage de démonstration : consolidation des ventes d'une PME à partir de
plusieurs sources hétérogènes, avec un jeu de 1 000 lignes volontairement sales
(doublons, dates invalides, quantités négatives, devises inconnues…).

**État : MVP `v1.0` livré, V2 en cours.** Semaine 1 de la V2 terminée :
exécution quotidienne planifiée (APScheduler), verrou anti-concurrence PostgreSQL,
origine des runs (`manuel`, `cli`, `planifie`). Suite `pytest`, `ruff` et
`mypy --strict` verts, CI GitHub Actions.

---

## Ce que le projet démontre

| Compétence | Preuve dans le dépôt |
| --- | --- |
| **Data Engineering** | Pipeline extract → transform → load : zone brute `raw_records` avec checksum SHA-256, typage Pydantic strict, 10 règles qualité modulaires, upsert idempotent par clé métier, lots transactionnels de 5 000, SCD2 clients/produits, reprise ciblée d'un lot en échec |
| **Data Analyst / qualité** | Indicateurs par run (taux de rejet global, par règle, par champ, avertissements), rejets motivés avec champ et valeur brute, export CSV des erreurs, rapport qualité HTML autonome avec lignée simple vente → brut → run → fichier |
| **Full Stack / API** | API REST versionnée `/api/v1` (runs, logs, CSV, lignée, reprise, identité), 5 écrans web serveur responsive sans build front, CLI `dataflow` native Windows, contrats de données JSON versionnés et détection de dérive |
| **Fiabilité / exploitation** | Exécution planifiée quotidienne (APScheduler) avec verrou anti-concurrence `pg_try_advisory_lock`, authentification HTTP Basic et rôles lecture/administration, en-têtes de sécurité, limitation de débit, logs JSON avec `correlation_id`, migrations Alembic réversibles (0001→0007), sauvegarde/restauration `pg_dump`/`pg_restore` testées, benchmark 100 000 lignes publié, CI GitHub Actions |

---

## Architecture

```text
Fichiers CSV/XLSX ──┐
                    ├─► EXTRACT ──► raw_records (brut, SHA-256)
API REST paginée ───┘                  │
                                       ▼
                       TRANSFORM + QUALITÉ Q1..Q10
                       (Pydantic strict, normalisation)
                         │ valid            │ invalide
                         ▼                  ▼
                  staged_records     rejected_records (règle, champ, valeur, motif)
                         │
                         ▼
                       LOAD (lots 5 000, transaction par lot)
                         │ upsert idempotent (clé métier + checksum)
                         ▼
              sales + customers/products (SCD2)
                         │
                         ▼
        SUIVI : API /api/v1, 5 écrans /ui, rapport HTML, lignée, CLI dataflow
```

- **Application** : `app/main.py` (FastAPI, middlewares corrélation / sécurité /
  débit), `app/api/` (routes), `app/security/` (comptes, rôles, limiteur),
  `app/extractors/`, `app/transform/`, `app/quality/`, `app/loaders/`,
  `app/runs/` (dont `execution.py`, chemin commun CLI/planificateur),
  `app/scheduler/`, `app/contracts/`, `app/ui/`, `app/cli.py`, `app/sauvegarde.py`.
- **Données** : PostgreSQL (`dataflow_etl`), migrations `migrations/versions/0001..0007`.
- **Contrats** : `contracts/{clients,produits,ventes}.v1.json`.
- **Décisions** : 9 ADR courts dans `docs/adr/`.

---

## Captures des 5 écrans

Captures réelles produites sur ce PC (Chrome 1366×900, données du run de démonstration).

| Vue d'ensemble — `/ui` | Sources — `/ui/sources` |
| --- | --- |
| ![Vue d'ensemble](docs/screenshots/01-vue-ensemble.png) | ![Sources](docs/screenshots/02-sources.png) |

| Pipeline et règles qualité — `/ui/pipeline` | Historique des runs — `/ui/runs` |
| --- | --- |
| ![Pipeline](docs/screenshots/03-pipeline.png) | ![Historique des runs](docs/screenshots/04-historique-runs.png) |

| Détail d'un run — `/ui/runs/{id}` |
| --- |
| ![Détail d'un run](docs/screenshots/05-detail-run.png) |

---

## Lancer le projet (Windows, Git Bash)

Prérequis : Python 3.12+ (testé 3.14.6), PostgreSQL 16+ (testé 18.4 sur 5432),
outils client PostgreSQL `pg_dump`/`psql` dans le `PATH` (pour la sauvegarde).

```bash
# 1. Environnement
py -3.14 -m venv .venv
source .venv/Scripts/activate
python -m pip install -e ".[dev]"

# 2. Base et configuration (une seule fois)
cp .env.example .env
# Dans .env : DATAFLOW_DATABASE_URL=postgresql+psycopg://dataflow:dataflow_local@127.0.0.1:5432/dataflow_etl
python -m alembic upgrade head

# 3. Comptes (authentification obligatoire sur /ui et /api/v1)
dataflow --log-level ERROR user create admin --role admin          # mot de passe masqué
dataflow --log-level ERROR user create lecteur --role reader

# 4. Lancer l'API et l'interface
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Ouvrir http://127.0.0.1:8000/ui (le navigateur demande identifiant et mot de passe)
```

Exécuter le jeu de démonstration :

```bash
dataflow validate data/demo/sales_dirty.csv        # 1 000 lues, 890 valides, 110 rejetées
dataflow run data/demo/sales_dirty.csv --pipeline demo --source demo-source
dataflow history --limit 10
```

Limites de débit et rôles par défaut : 120 requêtes / 60 s par adresse
(configurable par `DATAFLOW_RATE_LIMIT_*`). `reader` consulte, `admin` peut aussi
reprendre un lot (`POST /api/v1/runs/{id}/resume`) et lister les comptes.

Exécution planifiée (V2) : au démarrage du serveur, une tâche APScheduler lance
un run complet chaque jour à 02:00 UTC sur `data/demo/sales_dirty.csv`. La tâche
se réinstalle sans doublon (identifiant stable) et ne tourne jamais en parallèle
d'un autre run : un verrou PostgreSQL refuse le second déclenchement. Réglages
dans `.env` : `DATAFLOW_SCHEDULER_ENABLED`, `DATAFLOW_SCHEDULER_HOUR`,
`DATAFLOW_SCHEDULER_MINUTE`, `DATAFLOW_SCHEDULER_TIMEZONE`,
`DATAFLOW_SCHEDULER_INPUT_FILE`, `DATAFLOW_SCHEDULER_PIPELINE`,
`DATAFLOW_SCHEDULER_SOURCE`, `DATAFLOW_SCHEDULER_BATCH_SIZE`. L'origine de chaque
run (`manuel`, `cli`, `planifie`) est visible dans l'API et sur `/ui/runs`.

Vérifier la qualité :

```bash
.venv/Scripts/ruff.exe check . && .venv/Scripts/ruff.exe format --check .
.venv/Scripts/mypy.exe
.venv/Scripts/python.exe -m pytest
```

## Pages et API utiles

- Santé (publique) : `GET /health`, `GET /api/v1/health`
- Documentation interactive : `http://127.0.0.1:8000/docs`
- Écrans : `/ui`, `/ui/sources`, `/ui/pipeline`, `/ui/runs`, `/ui/runs/{id}` (authentifiés)
- API runs (authentifiée) : `GET /api/v1/runs`, `GET /api/v1/runs/{id}`,
  `GET /api/v1/runs/{id}/logs`, `GET /api/v1/runs/{id}/errors.csv`,
  `GET /api/v1/runs/{id}/report.html`, `POST /api/v1/runs/{id}/resume` (admin),
  `GET /api/v1/sales/{business_key}/lineage`, `GET /api/v1/auth/me`,
  `GET /api/v1/auth/users` (admin)
- CLI : `dataflow run`, `validate`, `history`, `contract`, `user`

---

## Preuves et documentation

- [ROADMAP.md](ROADMAP.md) — phases et état d'avancement (V2 semaine 1 terminée).
- [docs/performance.md](docs/performance.md) — benchmark 100 000 lignes : méthode,
  machine, temps par étape, débit, mémoire.
- [docs/backup_restore.md](docs/backup_restore.md) — procédure `pg_dump` /
  `pg_restore` testée, objectifs **RPO 24 h / RTO 2 h**.
- [docs/demo_script.md](docs/demo_script.md) — scénario de démo vidéo minuté
  (2 min 45), écrans et texte à dire.
- [docs/data_dictionary.md](docs/data_dictionary.md) — colonnes, types, clés
  métier et règles Q1 à Q10.
- [docs/adr/](docs/adr/) — décisions d'architecture, dont
  [0008 — sécurité, rôles, sauvegarde et livraison](docs/adr/0008-securite-sauvegarde-livraison.md)
  et [0009 — planificateur, verrou et origine des runs](docs/adr/0009-planificateur-verrou-origine.md).
- `contracts/` — contrats de données versionnés (clients, produits, ventes) et
  détection de dérive via `dataflow contract ventes <fichier>`.
- `data/demo/` — jeu sale `sales_dirty.csv` (1 000 lignes) et sortie propre
  attendue `sales_clean.csv` (890 lignes), génération déterministe.

## Schéma PostgreSQL (migration `0007`, head)

| Table | Rôle |
| --- | --- |
| `app_users` | Comptes locaux (`reader`/`admin`), empreinte scrypt, actif/inactif |
| `data_sources`, `pipelines` | Sources déclarées et pipelines rattachés |
| `pipeline_runs` | Exécutions, volumes, erreurs, rapports JSON, `correlation_id`, `run_logs`, origine (`trigger_origin`) |
| `import_files`, `raw_records` | Fichiers importés (checksum SHA-256 unique) et lignes brutes |
| `staged_records`, `rejected_records` | Lignes valides normalisées et rejets motivés |
| `customers`, `products` | Référentiels SCD2 (version, `is_current`, `valid_from`/`valid_to`) |
| `sales` | Ventes consolidées, clé métier unique, checksum ligne, lien de lignée |

Migrations réversibles (`downgrade base` puis `upgrade head` vérifiés en CI et en
test) : `0001` socle, `0002` schéma, `0003` transformation/qualité, `0004`
chargement/SCD2, `0005` suivi/lignée, `0006` authentification, `0007` origine
des runs.

## Limites connues du MVP

- Authentification HTTP Basic : à servir derrière HTTPS en production ; un seul
  processus pour la limitation de débit (Redis hors périmètre MVP).
- Le planificateur est en mémoire : il ne rattrape pas les exécutions manquées
  quand le serveur est arrêté, et un seul processus sert la limitation de débit.
  Pas de chargement incrémental ni d'alertes : prévus en V2 dans la
  [ROADMAP](ROADMAP.md).
- Les sauvegardes `pg_dump` ne contiennent pas les rôles globaux PostgreSQL.

## Licence

[MIT](LICENSE) © 2026 Johan
