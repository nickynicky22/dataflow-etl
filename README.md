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

**État : MVP `v1.0` livré, V2 en cours.** Semaines 1 à 4 de la V2 terminées :
exécution planifiée avec verrou anti-concurrence, rapport qualité PDF, trois rôles
(`reader`, `operator`, `admin`), rétention automatisée, lignée visuelle, vue
d'impact, chargement incrémental versionné et export quotidien pour StockMind-AI.
Suite `pytest`, `ruff` et `mypy --strict` verts, CI GitHub Actions.

---

## Ce que le projet démontre

| Compétence | Preuve dans le dépôt |
| --- | --- |
| **Data Engineering** | Pipeline extract → transform → load : zone brute `raw_records` avec checksum SHA-256, typage Pydantic strict, 10 règles qualité modulaires, chargement incrémental par clé métier + empreinte, historique SCD2 des ventes et des référentiels, lots transactionnels de 5 000, reprise ciblée d'un lot en échec, export CSV quotidien vers StockMind-AI |
| **Data Analyst / qualité** | Indicateurs par run (taux de rejet global, par règle, par champ, avertissements), rejets motivés avec champ et valeur brute, export CSV des erreurs, rapport qualité HTML et **rapport PDF** (résumé simple, chiffres expliqués, glossaire, graphiques, lignée, actions) |
| **Full Stack / API** | API REST versionnée `/api/v1` (runs, logs, CSV, lignée, reprise, identité), écrans web serveur responsive sans build front (dont **lignée visuelle** et **vue d'impact**), CLI `dataflow` native Windows, contrats de données JSON versionnés et détection de dérive |
| **Fiabilité / exploitation** | Exécution planifiée quotidienne (APScheduler) avec verrou anti-concurrence `pg_try_advisory_lock`,   rétention automatisée des données anciennes sans casser la lignée, export quotidien avec manifeste et empreintes, authentification HTTP Basic et rôles lecture/exploitation/administration, en-têtes de sécurité, limitation de débit, logs JSON avec `correlation_id`, migrations Alembic réversibles (0001→0009), sauvegarde/restauration testées, benchmark 100 000 lignes publié, CI GitHub Actions |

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
       sales (courant) + sale_versions (SCD2) + customers/products (SCD2)
                         │
                         ├─► SUIVI : API /api/v1, écrans /ui, rapports, lignée
                         └─► EXPORT : exports/stockmind/<date>/ (CSV + manifeste)
```

- **Application** : `app/main.py` (FastAPI, middlewares corrélation / sécurité /
  débit), `app/api/` (routes), `app/security/` (comptes, rôles, limiteur),
  `app/extractors/`, `app/transform/`, `app/quality/`, `app/loaders/`,
  `app/runs/` (dont `execution.py`, `rapport_pdf.py`, `parcours.py`, `impact.py`),
  `app/scheduler/`, `app/retention.py`, `app/exports/stockmind.py`, `app/contracts/`,
  `app/ui/`, `app/cli.py`, `app/sauvegarde.py`.
- **Données** : PostgreSQL (`dataflow_etl`), migrations `migrations/versions/0001..0009`.
- **Contrats** : `contracts/{clients,produits,ventes}.v1.json` et
  `docs/stockmind_export.md` pour StockMind-AI.
- **Décisions** : 13 ADR courts dans `docs/adr/`.

---

## Captures de l'interface

Captures réelles produites sur ce PC (1440×1000 sur bureau, 390×844 sur mobile,
thème sombre, données de démonstration). Le détail du design system, les
références et les maquettes sont dans `docs/design/` (ADR 0013).

| Vue d'ensemble — `/ui` | Sources — `/ui/sources` |
| --- | --- |
| ![Vue d'ensemble](docs/screenshots/ui/01-vue-ensemble-bureau.png) | ![Sources](docs/screenshots/ui/02-sources-bureau.png) |

| Pipeline et règles qualité — `/ui/pipeline` | Historique des runs — `/ui/runs` |
| --- | --- |
| ![Pipeline](docs/screenshots/ui/03-pipeline-bureau.png) | ![Historique des runs](docs/screenshots/ui/04-historique-runs-bureau.png) |

| Détail d'un run — `/ui/runs/{id}` | Vue d'impact — `/ui/impact` |
| --- | --- |
| ![Détail d'un run](docs/screenshots/ui/05-detail-run-bureau.png) | ![Vue d'impact](docs/screenshots/ui/06-impact-bureau.png) |

| Vue d'ensemble mobile (390 px) | Historique des runs mobile | Détail d'un run mobile |
| --- | --- | --- |
| ![Vue d'ensemble mobile](docs/screenshots/ui/01-vue-ensemble-mobile.png) | ![Historique mobile](docs/screenshots/ui/04-historique-runs-mobile.png) | ![Détail mobile](docs/screenshots/ui/05-detail-run-mobile.png) |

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
dataflow --log-level ERROR user create exploitation --role operator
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
(configurable par `DATAFLOW_RATE_LIMIT_*`). Trois rôles : `reader` consulte les
écrans et l'API ; `operator` peut en plus lancer un run (`POST /api/v1/runs`) et
reprendre un lot (`POST /api/v1/runs/{id}/resume`) ; `admin` gère aussi les
comptes (`GET /api/v1/auth/users`).

Exécution planifiée (V2) : au démarrage du serveur, une tâche APScheduler lance
un run complet chaque jour à 02:00 UTC sur `data/demo/sales_dirty.csv`. La tâche
se réinstalle sans doublon (identifiant stable) et ne tourne jamais en parallèle
d'un autre run : un verrou PostgreSQL refuse le second déclenchement. Réglages
dans `.env` : `DATAFLOW_SCHEDULER_ENABLED`, `DATAFLOW_SCHEDULER_HOUR`,
`DATAFLOW_SCHEDULER_MINUTE`, `DATAFLOW_SCHEDULER_TIMEZONE`,
`DATAFLOW_SCHEDULER_INPUT_FILE`, `DATAFLOW_SCHEDULER_PIPELINE`,
`DATAFLOW_SCHEDULER_SOURCE`, `DATAFLOW_SCHEDULER_BATCH_SIZE`. L'origine de chaque
run (`manuel`, `cli`, `planifie`) est visible dans l'API et sur `/ui/runs`.

Rapport qualité PDF et rétention (V2) :

```bash
dataflow report 126 --output docs/rapports/rapport_qualite_run_126.pdf
dataflow retention --dry-run      # montre ce qui serait supprimé
```

Le rapport PDF contient un résumé en langage simple, les chiffres clés expliqués,
un glossaire, deux graphiques, les rejets par règle et par champ avec exemples,
la lignée simple des ventes et des actions concrètes. La rétention tourne chaque
jour à 03:00 par défaut (`DATAFLOW_RETENTION_*`) et garde toute donnée reliée à
une vente conservée ; voir [docs/retention.md](docs/retention.md).

Chargement incrémental et export StockMind-AI (V2, semaine 4) :

```bash
dataflow run data/demo/sales_dirty.csv --full   # réapplique les lignes stagées
dataflow export-stockmind 126                  # écrit exports/stockmind/AAAA-MM-JJ/
```

Une vente est reconnue par sa clé métier et l'empreinte SHA-256 de son contenu.
Une ligne identique est ignorée ; une ligne modifiée met à jour `sales` et crée
une version dans `sale_versions` ; les référentiels clients/produits restent en
SCD2. `--full` force le retraitement des lignes déjà stagées, sans créer de
version pour un contenu inchangé. L'export contient `produits.csv`,
`clients.csv`, `ventes.csv`, `synthese_produits.csv` et `manifest.json` (noms,
nombres de lignes, empreintes). Le contrat complet est dans
[docs/stockmind_export.md](docs/stockmind_export.md). Il part automatiquement à
la fin d'un run planifié réussi, et un run raté n'écrit rien. Réglages :
`DATAFLOW_STOCKMIND_EXPORT_ENABLED`, `DATAFLOW_STOCKMIND_EXPORT_DIR`.

Lignée visuelle et vue d'impact (V2, semaine 3) :

- `/ui/sales/{business_key}/lineage` — parcours d'une vente : fichier source →
  enregistrement brut → ligne validée → table métier → versions SCD2, avec dates,
  run, statut et règles appliquées. Un lien part de chaque vente listée sur le
  détail d'un run.
- `/ui/raw/{id}/lineage` — même parcours pour une ligne rejetée.
- `/ui/impact` — catalogue des fichiers, règles et contrats ; puis
  `?file_id=`, `?rule=Q4` ou `?contract=ventes` pour voir les runs, rejets,
  ventes et écarts de dérive concernés. Aucun schéma modifié, donc aucune
  migration pour cette semaine.

Vérifier la qualité :

```bash
.venv/Scripts/ruff.exe check . && .venv/Scripts/ruff.exe format --check .
.venv/Scripts/mypy.exe
.venv/Scripts/python.exe -m pytest
```

## Pages et API utiles

- Santé (publique) : `GET /health`, `GET /api/v1/health`
- Documentation interactive : `http://127.0.0.1:8000/docs`
- Écrans : `/ui`, `/ui/sources`, `/ui/pipeline`, `/ui/runs`, `/ui/runs/{id}`,
  `/ui/impact`, `/ui/sales/{business_key}/lineage`, `/ui/raw/{id}/lineage`
  (authentifiés)
- API runs (authentifiée) : `GET /api/v1/runs`, `GET /api/v1/runs/{id}`,
  `GET /api/v1/runs/{id}/logs`, `GET /api/v1/runs/{id}/errors.csv`,
  `GET /api/v1/runs/{id}/report.html`, `GET /api/v1/runs/{id}/report.pdf`,
  `POST /api/v1/runs` (operator), `POST /api/v1/runs/{id}/resume` (operator),
  `GET /api/v1/sales/{business_key}/lineage`, `GET /api/v1/auth/me`,
  `GET /api/v1/auth/users` (admin)
- CLI : `dataflow run`, `validate`, `history`, `contract`, `report`, `retention`,
  `user`

---

## Preuves et documentation

- [ROADMAP.md](ROADMAP.md) — phases et état d'avancement (V2 semaine 1 terminée).
- [docs/performance.md](docs/performance.md) — benchmark 100 000 lignes : méthode,
  machine, temps par étape, débit, mémoire.
- [docs/backup_restore.md](docs/backup_restore.md) — procédure `pg_dump` /
  `pg_restore` testée, objectifs **RPO 24 h / RTO 2 h**.
- [docs/retention.md](docs/retention.md) — ce qui est supprimé et ce qui est
  gardé par la rétention.
- [docs/rapports/rapport_qualite_run_126.pdf](docs/rapports/rapport_qualite_run_126.pdf)
  — exemple réel de rapport PDF sur le run de démonstration (1 000 lignes).
- [docs/demo_script.md](docs/demo_script.md) — scénario de démo vidéo minuté
  (2 min 45), écrans et texte à dire.
- [docs/data_dictionary.md](docs/data_dictionary.md) — colonnes, types, clés
  métier et règles Q1 à Q10.
- [docs/adr/](docs/adr/) — décisions d'architecture, dont
  [0008 — sécurité, rôles, sauvegarde et livraison](docs/adr/0008-securite-sauvegarde-livraison.md)
  [0009 — planificateur, verrou et origine des runs](docs/adr/0009-planificateur-verrou-origine.md),
  [0010 — rapport PDF, rôles et rétention](docs/adr/0010-rapport-pdf-roles-retention.md)
  et [0011 — lignée visuelle et vue d'impact](docs/adr/0011-lignee-visuelle-vue-impact.md).
- `contracts/` — contrats de données versionnés (clients, produits, ventes) et
  détection de dérive via `dataflow contract ventes <fichier>`.
- `data/demo/` — jeu sale `sales_dirty.csv` (1 000 lignes) et sortie propre
  attendue `sales_clean.csv` (890 lignes), génération déterministe.

## Schéma PostgreSQL (migration `0008`, head)

| Table | Rôle |
| --- | --- |
| `app_users` | Comptes locaux (`reader`/`operator`/`admin`), empreinte scrypt, actif/inactif |
| `data_sources`, `pipelines` | Sources déclarées et pipelines rattachés |
| `pipeline_runs` | Exécutions, volumes, erreurs, rapports JSON, `correlation_id`, `run_logs`, origine (`trigger_origin`) |
| `rejected_records` | Rejets motivés, reliés au fichier, au run et à la ligne brute (source des vues d'impact) |
| `import_files`, `raw_records` | Fichiers importés (checksum SHA-256 unique) et lignes brutes |
| `staged_records`, `rejected_records` | Lignes valides normalisées et rejets motivés |
| `customers`, `products` | Référentiels SCD2 (version, `is_current`, `valid_from`/`valid_to`) |
| `sales` | Ventes consolidées (version courante), clé métier unique, checksum ligne, lien de lignée |
| `sale_versions` | Historique SCD2 du contenu des ventes (version, `is_current`, `valid_from`/`valid_to`, run d'origine) |

Migrations réversibles (`downgrade base` puis `upgrade head` vérifiés en CI et en
test) : `0001` socle, `0002` schéma, `0003` transformation/qualité, `0004`
chargement/SCD2, `0005` suivi/lignée, `0006` authentification, `0007` origine
des runs, `0008` rôle exploitation, `0009` historique des ventes.

## Limites connues du MVP

- Authentification HTTP Basic : à servir derrière HTTPS en production ; un seul
  processus pour la limitation de débit (Redis hors périmètre MVP).
- Le planificateur est en mémoire : il ne rattrape pas les exécutions manquées
  quand le serveur est arrêté, et un seul processus sert la limitation de débit.
- La rétention ne supprime jamais une vente ; elle garde les fichiers, lignes
  brutes et runs dont dépend une vente conservée.
- Pas encore d'alertes e-mail/Slack ni de métriques Prometheus : prévues dans
  la suite de la V2 ([ROADMAP](ROADMAP.md)).
- L'export StockMind-AI est une photographie complète : il n'est pas limité aux
  ventes du run qui le déclenche.
- Les sauvegardes `pg_dump` ne contiennent pas les rôles globaux PostgreSQL.

## Licence

[MIT](LICENSE) © 2026 Johan
