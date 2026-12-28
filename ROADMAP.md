# ROADMAP — DataFlow ETL

Suivi de la construction, reprise du plan du cahier des charges v2.0 (§12).
Aucune date imposée : l'ordre des phases prime. Une phase n'est terminée que
lorsque ses tests, le lint et le typage passent en CI.

Légende : ✅ terminé · 🚧 en cours · ⬜ à faire

---

## Phase 0 — Socle (terminée)

- ✅ Cas métier et dictionnaire de données (`docs/data_dictionary.md`)
- ✅ Jeu de démonstration `sales_dirty.csv` (1 000 lignes) et fichier propre attendu
- ✅ Dépôt Git, `.gitignore`, `.env.example`, licence MIT, README
- ✅ Docker Compose : PostgreSQL 16 (port 5433, volume dédié)
- ✅ Squelette FastAPI : `app/`, `extractors/`, `transform/`, `quality/`,
  `loaders/`, `api/`, `models/`, `config/`
- ✅ Pydantic Settings, endpoint `/health` et `/api/v1/health` (avec statut base)
- ✅ SQLAlchemy 2 + Alembic, migration initiale `0001`
- ✅ `pyproject.toml` : ruff, mypy (`strict`), pytest
- ✅ CI GitHub Actions verte (ruff, mypy, pytest, migration Alembic sur PostgreSQL 16)
- ✅ ADR 0001 — architecture
- ✅ Tests : santé, configuration, lecture du CSV de démonstration
- ✅ Démarrage local documenté (Python 3.14, PostgreSQL 18.4 local sur 5432)

## Semaine 1 — Schéma, import, zone brute

- ✅ Schéma PostgreSQL complet (sources, pipelines, runs, raw/staged, rejets,
  tables métier, index obligatoires) + migrations — migration `0002`
- ✅ Import CSV/XLSX : extension, taille ≤ 50 Mo, encodage, séparateur, feuille,
  colonnes attendues (F02)
- ✅ Zone brute `raw_records` avec checksum SHA-256 (F04), rapport d'import
  (lues, insérées, rejetées, raisons) et déduplication par checksum fichier
- ✅ Extraction API REST paginée avec retry borné (F03)
- ✅ Helper de test : base PostgreSQL de test et fixtures (`tests/test_import_db.py`)
- ✅ Premiers tests unitaires d'extraction (CSV/XLSX, fichiers d'exemple)

## Semaine 2 — Transformation et qualité (terminée)

- ✅ Transformation typée Pydantic : clients, produits et ventes (dates ISO/FR,
  nombres et montants `Decimal`, devises, longueurs, énumérations, `amount`
  calculé, champs supplémentaires interdits) avec normalisation avant validation
  (espaces, casse des e-mails, séparateurs de milliers, devises) (F05)
- ✅ Règles qualité Q1 à Q10 : un module par règle, code stable, libellé court,
  sévérité (bloquante ou avertissement), motif lisible ; une ligne valide passe
  vers `staged_records`, une ligne invalide va dans `rejected_records` avec
  code règle, champ, valeur brute et message (F06)
- ✅ Migration `0003` réversible : champs de rejet motivé (`field_name`,
  `raw_value`, `run_id`, `raw_record_id`), staging (`run_id`, `entity_type`,
  `quality_warnings`) et rapport du run (`quality_report`)
- ✅ Indicateurs qualité par `pipeline_run` : lignes lues, valides, rejetées,
  taux de rejet par règle et par champ, avertissements, exposés dans le rapport
  du run (sans nouveau endpoint public)
- ✅ Rejouabilité : relancer la transformation d'un run ne crée aucun doublon
  (`rows_skipped`, lignes déjà stagées ou rejetées ignorées)
- ✅ Tests : rejet et passage pour chaque règle Q1 à Q10, modèles et
  normalisation, jeu de démonstration multi-règles (890 stagées, 110 rejetées),
  idempotence, intégration PostgreSQL sur base migrée, migration réversible
- ✅ Couverture ≥ 85 % sur transformations et règles : 90 % mesurée sur
  `app.transform` et `app.quality`

## Semaine 3 — Chargement idempotent et SCD2 (terminée)

- ✅ Upsert par clé métier (`sales.business_key` unique), lots de 5 000,
  transaction par lot (F07)
- ✅ Idempotence : même clé + même checksum (`sales.row_checksum`) = aucun
  rechargement (F10), `force_reprocess` pour recharger malgré tout
- ✅ Référentiels clients/produits en SCD2 : colonnes `version`, `is_current`,
  `valid_from`, `valid_to`, fermeture de l'ancienne version, une seule version
  courante par clé métier (contrainte partielle unique)
- ✅ Migration `0004` réversible : `sales.row_checksum`, `customers.version`,
  `products.version` (+ unicité clé/version), `pipeline_runs.load_report`
- ✅ Rapport de chargement du run : lignes chargées, insérées, mises à jour,
  inchangées et versions SCD2 créées, sans nouvel endpoint public
- ✅ Tests d'intégration PostgreSQL : chargement initial, rejeu identique,
  changement d'attribut puis retour à une valeur antérieure, plusieurs runs
  successifs, `force_reprocess`, rollback d'un lot en échec, 0 doublon

## Semaine 4 — API, suivi et CLI (terminée)

- ✅ Runs : statut, volumes (lues, valides, rejetées, chargées), logs
  synthétiques du run et erreurs en CSV (F09) — `GET /api/v1/runs`,
  `/runs/{id}`, `/runs/{id}/logs`, `/runs/{id}/errors.csv`
- ✅ Reprise d'un lot en échec (`POST /api/v1/runs/{id}/resume`),
  rejouant uniquement les lots en erreur sans doublon ; lignée simple d'une
  vente vers son brut, son run et son fichier source (F13) —
  `GET /api/v1/sales/{business_key}/lineage`
- ✅ CLI `dataflow run`, `dataflow validate`, `dataflow history` (F16),
  utilisable sur Windows sans `make` (point d'entrée installé par le paquet)
- ✅ Logs applicatifs JSON avec `correlation_id` propagé de la requête HTTP
  (ou de la CLI) au run (`X-Correlation-ID`, `pipeline_runs.correlation_id`,
  `run_logs`)
- ✅ Migration `0005` réversible : `pipeline_runs.correlation_id`,
  `pipeline_runs.run_logs`, `sales.staged_record_id` (test downgrade/upgrade)
- ✅ ADR 0006 — API de suivi, reprise ciblée, lignée et CLI
- ✅ Tests : API runs/CSV/lignée, reprise de lot (service et API), CLI run/
  validate/history, logs JSON et corrélation, migration réversible

## Semaine 5 — Interface et contrats de données (terminée)

- ✅ 5 écrans MVP servis par l'application (`/ui`, `/ui/sources`, `/ui/pipeline`,
  `/ui/runs`, `/ui/runs/{id}`), HTML sobre et responsive sans dépendance lourde,
  branchés sur les fonctions et modèles de l'API existante
- ✅ Contrats de données versionnés (`contracts/clients.v1.json`,
  `produits.v1.json`, `ventes.v1.json`) et détection de dérive structure + valeurs
  avec rapport clair (`app/contracts/`, CLI `dataflow contract`) (F14)
- ✅ Rapport qualité exportable en HTML autonome
  (`GET /api/v1/runs/{id}/report.html`) : indicateurs du run, chargement, logs
  et lignée simple des ventes
- ✅ ADR 0007 — interface, contrats et rapport ; aucun changement de schéma
  (migration `0005` toujours `head`, réversibilité testée)
- ✅ Tests : chaque écran et route (succès, filtre, 404, échappement), contrats et
  dérive (structure, types, domaines, bornes, dates, jeu propre/sale), export du
  rapport ; `ruff`, `mypy` et suite `pytest` verts

## Semaine 6 — Durcissement et livraison (terminée)

- ✅ Authentification HTTP Basic et rôles (`reader`, `admin`) sur comptes locaux
  `app_users` (mots de passe scrypt), commandes CLI `dataflow user create/list/
  disable/set-password`, migration `0006` réversible
- ✅ En-têtes de sécurité (CSP, `X-Content-Type-Options`, `X-Frame-Options`,
  `Referrer-Policy`, `Permissions-Policy`, COOP, HSTS en production) et
  limitation de débit en mémoire (fenêtre glissante, `429` + `Retry-After`)
- ✅ Benchmark 100 000 lignes publié (`docs/performance.md`) avec méthode,
  machine, temps par étape, débit et mémoire (`scripts/benchmark_100k.py`) ;
  requêtes découpées par lots (limite PostgreSQL 65 535 paramètres) et ventes
  préchargées par lot au chargement
- ✅ Sauvegarde `pg_dump` et restauration `pg_restore` réellement testées
  (`app/sauvegarde.py`, `scripts/backup_db.py`, `scripts/restore_db.py`,
  `tests/test_backup_restore_db.py`), procédure et objectifs RPO 24 h / RTO 2 h
  dans `docs/backup_restore.md`
- ✅ README orienté recruteur : présentation, architecture, captures des
  5 écrans (`docs/screenshots/`), lancement, preuves ; ROADMAP à jour
- ✅ Script de démo vidéo minuté (`docs/demo_script.md`), vidéo narrée non
  enregistrée sur ce PC faute de microphone
- ✅ ADR 0008 — sécurité, sauvegarde et livraison
- ✅ Tests : authentification, rôles, en-têtes de sécurité, limitation de débit,
  comptes CLI, réversibilité migration `0006`, sauvegarde/restauration réelle ;
  `ruff`, `mypy` et suite `pytest` verts, `git status` propre
- ✅ Commit de livraison, push `main` et tag `v1.0`

## V2 — 4 semaines

### Semaine 1 — Exécution planifiée (terminée)

- ✅ Planificateur APScheduler intégré : run complet quotidien à 02:00 UTC par
  défaut, heure/minute/fuseau configurables (`DATAFLOW_SCHEDULER_*`) et
  désactivable ; réglages dans `.env.example`
- ✅ Verrou anti-concurrence PostgreSQL (`pg_try_advisory_lock`) commun à la CLI
  et au planificateur : le second déclenchement est refusé avec un message clair,
  et le verrou est libéré même si le run plante
- ✅ Origine du déclenchement (`manuel`, `cli`, `planifie`) sur
  `pipeline_runs.trigger_origin`, visible dans l'API et sur `/ui/runs` ;
  migration `0007` réversible testée `downgrade` puis `upgrade`
- ✅ Réinstallation de la tâche au démarrage sans doublon (identifiant stable,
  `replace_existing`) et arrêt propre au `shutdown`
- ✅ Tests : planification par défaut et configurable, refus du second run,
  libération du verrou après erreur, origine API/UI, réinstallation au démarrage,
  migration réversible ; `ruff`, `ruff format --check`, `mypy` et `pytest` verts
- ✅ README, ROADMAP et ADR 0009 à jour

- ✅ APScheduler + verrou anti-concurrence

### Semaine 2 — Rapport PDF, rôles fins et rétention (terminée)

- ✅ Rapport qualité PDF (`app/runs/rapport_pdf.py`, ReportLab) : page de résumé
  en langage simple, chiffres clés expliqués, glossaire (run, ligne brute, ligne
  validée, rejet, règle qualité, lignée, SCD2), rejets par règle et par champ
  avec exemple de ligne fautive, deux graphiques, lignée simple des ventes et
  conclusion avec actions ; en-tête, pied de page, date et `Page X / Y`
- ✅ Export disponible par l'API (`GET /api/v1/runs/{id}/report.pdf`) et la CLI
  (`dataflow report <run_id> --output <fichier>`) ; bouton PDF sur l'écran détail
- ✅ Trois rôles : `reader` (lecture), `operator` (lecture, lancement
  `POST /api/v1/runs`, reprise de lot) et `admin` (tout, plus comptes) ;
  migration `0008` réversible, refus 403 explicite et testé par rôle
- ✅ Rétention automatisée : durées configurables pour fichiers importés, lignes
  brutes et runs (`DATAFLOW_RETENTION_*`), tâche quotidienne à 03:00, commande
  `dataflow retention [--dry-run]`, garde systématique de la lignée des ventes
  conservées ; documentée dans `docs/retention.md`
- ✅ PDF de démonstration réel sur le run 126 (1 000 lignes) :
  `docs/rapports/rapport_qualite_run_126.pdf`
- ✅ Tests : contenu et validité du PDF (pypdf), droits par rôle, refus du
  lancement, rétention (garde de lignée, suppression, mode audit), migration
  `0008` `downgrade` puis `upgrade` ; `ruff`, `ruff format --check`, `mypy`,
  `pytest` verts, `git status` propre
- ✅ README, ROADMAP et ADR 0010 à jour
### Semaine 3 — Lignée visuelle et vue d'impact (terminée)

- ✅ Parcours visuel d'une vente (`/ui/sales/{business_key}/lineage`) : fichier
  source → enregistrement brut → ligne validée ou rejetée → table métier →
  versions SCD2, avec dates, run, statut, règles et sens du flux ; HTML/CSS
  simple, sans JavaScript, lisible sur mobile
- ✅ Parcours d'une ligne rejetée (`/ui/raw/{id}/lineage`) avec motif et règle
- ✅ Vue d'impact (`/ui/impact`) : par fichier (`?file_id=`) les runs, rejets par
  règle et ventes liées ; par règle (`?rule=Q4`) les rejets, fichiers touchés et
  ventes des runs concernés ; par contrat (`?contract=ventes`) les écarts de
  dérive observés (structure + valeurs des lignes brutes) et les règles liées
- ✅ Accès depuis le détail d'un run (liste des ventes, bouton d'impact) et
  depuis la navigation ; pages protégées par le rôle lecture existant, messages
  clairs si la donnée, la règle, le contrat ou le fichier n'existe pas
- ✅ Réutilisation de `lignee_vente`, `detecter_derive`, `get_regle` et des
  modèles existants ; aucun changement de schéma, donc aucune migration
- ✅ Tests : contenu des deux vues, exactitude des liens pour le jeu de
  démonstration, cas vides et introuvables, accès par rôle ; `ruff`,
  `ruff format --check`, `mypy`, `pytest` verts, `git status` propre
- ✅ README, ROADMAP et ADR 0011 à jour


### Semaine 4 — Chargement incrémental et export StockMind-AI (terminée)

- ✅ Reconnaissance d'une vente par clé métier + empreinte SHA-256 du contenu :
  ligne identique ignorée, ligne modifiée mise à jour et versionnée, ligne
  nouvelle insérée, aucun doublon
- ✅ Historique SCD2 des ventes (`sale_versions`) : une version courante par
  vente, ancienne version fermée (`valid_to`), migration `0009` réversible
  testée `downgrade` puis `upgrade`, reprise des 890 ventes existantes
- ✅ Option `--full` (alias `--force`) pour réappliquer toutes les lignes
  stagées ; aucun doublon et aucune version créés pour un contenu inchangé
- ✅ Export quotidien StockMind-AI dans `exports/stockmind/AAAA-MM-JJ/` :
  `produits.csv`, `clients.csv`, `ventes.csv`, `synthese_produits.csv` en CSV
  UTF-8, plus `manifest.json` (nom, nombre de lignes, empreinte SHA-256)
- ✅ Déclenchement automatique à la fin d'un run planifié réussi et commande
  manuelle `dataflow export-stockmind <run_id>` ; run raté ou introuvable =
  aucun export ; export en lecture seule, dossier remplacé en entier
- ✅ Contrat d'export `docs/stockmind_export.md` : colonnes, types, règles
  (une ligne par produit, par client et par vente) et rôle du manifeste
- ✅ Export de démonstration réel sur le run 126 :
  `exports/stockmind/2026-12-27/` (12 produits, 40 clients, 890 ventes,
  12 synthèses, 954 lignes de données)
- ✅ Tests : ligne nouvelle/modifiée/inchangée, doublon, `--full`, contenu et
  manifeste de l'export, fichier inchangé, run raté, CLI, planificateur,
  migration `0009` ; `ruff`, `ruff format --check`, `mypy`, `pytest` verts
- ✅ README, ROADMAP et ADR 0012 à jour

- ✅ Chargement incrémental et alimentation quotidienne de StockMind-AI
- ⬜ Alertes e-mail/Slack, métriques Prometheus `/metrics` (semaine 5)

### Refonte de l'interface (terminée)

- ✅ Design system sombre et technique : `app/ui/static/tokens.css` (couleurs,
  typographie, espacements, durées), `app/ui/static/app.css`, un accent orange
  `#ff7a2f`, statuts lisibles en français, chiffres en `tabular-nums`
- ✅ Composants réutilisables (`app/ui/composants.py`) : bouton, badge de
  statut, carte KPI, jauge, tableau, onglets accessibles, alerte, état vide,
  squelette, graphique de débit en SVG fait main
- ✅ Cinq écrans réécrits en pages découpées (`layout.py`, `pages.py`,
  `pages_detail.py`, `pages_impact.py`) ; mêmes routes, mêmes textes et mêmes
  liens ; aucune dépendance nouvelle, aucun CDN, polices système
- ✅ Motion utile et parcimonieuse (`app/ui/static/app.js`, JS natif) : compteurs,
  jauges, tracé du graphique, transitions d'onglets, frise Extraction → Staging
  → Validation → Chargement → Export liée au défilement ;
  `prefers-reduced-motion` neutralise tout
- ✅ Accessibilité : contraste AA, focus visible, lien d'évitement, onglets au
  clavier (flèches, Home, Fin), responsive jusqu'à 390 px, thème d'impression
- ✅ Références, maquettes bureau/mobile dans `docs/design/`, captures réelles
  bureau/mobile dans `docs/screenshots/ui/`, ADR 0013 ; aucun changement de
  schéma, aucune migration
- ✅ Tests : contraintes `/ui` existantes inchangées (`ruff`, `ruff format
  --check`, `mypy`, `pytest` verts)

## V3 — évolution

- ⬜ Détection statistique d'anomalies (z-score, IQR, dérive)
- ⬜ CDC et connecteurs SaaS
- ⬜ SDK de connecteurs, Airflow/Prefect, dbt, Great Expectations, OpenLineage
- ⬜ Catalogue de métadonnées, multi-projets, webhooks

---

## Règles de progression

1. Une phase se termine par : tests verts, `ruff check`, `ruff format --check`, `mypy` verts.
2. Aucune fonctionnalité d'une semaine suivante n'est commencée avant la fin de la précédente.
3. Chaque décision structurante produit un ADR court dans `docs/adr/`.
4. Le jeu de démonstration reste la référence de bout en bout.
