# ADR 0006 — API de suivi, reprise ciblée, lignée et CLI

## Statut

Accepté — semaine 4.

## Contexte

Les runs produisent des rapports qualité et de chargement, mais aucun accès
externe ne permet encore de suivre leur statut, d'exporter les erreurs ou de
reprendre un lot en échec. Il faut aussi relier une vente chargée à sa ligne
brute, à son run et à son fichier source, tracer un `correlation_id` de la
requête HTTP jusqu'au run, et offrir une CLI utilisable sur Windows sans `make`.

## Décision

1. **Suivi des runs par l'API** (`app/api/routes/runs.py`, `app/runs/suivi.py`) :
   `GET /api/v1/runs`, `GET /api/v1/runs/{id}`, `GET /api/v1/runs/{id}/logs`,
   `GET /api/v1/runs/{id}/errors.csv` (export CSV des rejets avec règle, champ,
   valeur brute, motif et payload). Les volumes consolidés sont lues, valides,
   rejetées et chargées.
2. **Logs synthétiques et `correlation_id`** : `pipeline_runs` reçoit
   `correlation_id` et `run_logs` (`jsonb`). Chaque étape (import, extraction,
   transformation, chargement par lot, reprise) ajoute une entrée horodatée
   avec le `correlation_id`. Le middleware HTTP lit ou génère l'en-tête
   `X-Correlation-ID`, l'expose dans la réponse et le pose dans une `ContextVar`
   lue par le formateur JSON (`app/logging_config.py`).
3. **Reprise ciblée d'un lot en échec** : `charger_run` enregistre dans
   `load_report.failed_batches` le numéro de lot, les identifiants de lignes
   stagées et l'erreur. `reprendre_lots` (service et
   `POST /api/v1/runs/{id}/resume`) rejoue uniquement ces lots, chacun dans sa
   propre transaction, avec l'upsert idempotent existant (donc sans doublon).
   Le rapport est cumulatif ; sans lot en échec, l'API renvoie `409`.
4. **Lignée simple** : `sales.staged_record_id` (clé étrangère optionnelle vers
   `staged_records`, `ON DELETE SET NULL`) relie la vente à son brut. Le service
   `lignee_vente` et `GET /api/v1/sales/{business_key}/lineage` remontent la
   vente, la ligne stagée, l'enregistrement brut, le run et le fichier source.
   Un repli par `run_id` et `business_key` couvre les ventes sans lien direct.
5. **CLI `dataflow`** (`app/cli.py`, point d'entrée `dataflow` dans
   `pyproject.toml`, `argparse` sans dépendance nouvelle) : `run` exécute
   import, transformation et chargement ; `validate` contrôle un fichier sans
   écrire en base ; `history` liste les runs (tableau ou `--json`). Les logs
   JSON de la CLI partent sur `stderr` pour ne pas mélanger la sortie.
6. **Migration `0005`** réversible : ajoute `pipeline_runs.correlation_id` et
   `run_logs`, `sales.staged_record_id` avec FK, contraintes et index, testée
   en `downgrade 0004` puis `upgrade head`.

## Conséquences

- Un run est auditable depuis l'API (statut, volumes, logs, erreurs CSV) et
  chaque vente est traçable jusqu'à son fichier source.
- Un lot en échec peut être repris seul après correction, sans rejouer les lots
  déjà validés ni créer de doublon.
- Chaque requête HTTP et chaque exécution CLI portent un `correlation_id`
  propagé dans les logs JSON et dans les journaux du run.
- La CLI fonctionne sur Windows sans `make` ; les tests d'intégration restent
  ignorés si PostgreSQL n'est pas joignable.
