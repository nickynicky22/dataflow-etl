# Sauvegarde et restauration PostgreSQL

## Objectifs de service

| Objectif | Valeur visée | Moyen |
| --- | --- | --- |
| **RPO** (perte de données maximale) | **24 h** | Sauvegarde `pg_dump` quotidienne au format personnalisé, horodatée et vérifiée par SHA-256 |
| **RTO** (durée maximale de remise en service) | **2 h** | Sauvegarde compacte, restauration en une commande `pg_restore`, migrations Alembic incluses dans le dump |

Ces objectifs supposent une sauvegarde par jour ouvrivable et testée au moins
une fois par trimestre sur une base dédiée. Sur ce PC (base locale de
démonstration), une sauvegarde et une restauration de contrôle prennent moins
d'une minute.

## Prérequis

- Client PostgreSQL dans le `PATH` : `pg_dump`, `pg_restore`, `psql`
  (PostgreSQL 18.4 sur ce PC, `C:\Program Files\PostgreSQL\18\bin`).
- La configuration de connexion est lue dans `.env`
  (`DATAFLOW_DATABASE_URL`), jamais écrite en clair dans Git.
- Les sauvegardes sont écrites dans `backups/`, ignoré par Git
  (`.gitignore` : `backups/`, `*.dump`). Ne jamais versionner un dump.

## Sauvegarde

### Commande recommandée (script du dépôt)

```bash
.venv/Scripts/python.exe scripts/backup_db.py
# ou vers un dossier externe :
.venv/Scripts/python.exe scripts/backup_db.py --dossier D:/sauvegardes
```

Le script :

1. lance `pg_dump --format=custom --no-owner --no-privileges` ;
2. transmet le mot de passe par `PGPASSWORD` (jamais sur la ligne de commande) ;
3. écrit `backups/dataflow_etl_AAAAMMJJ_HHMMSS.dump` ;
4. calcule la taille, la durée et l'empreinte SHA-256 et les affiche en JSON.

### Vérifier une sauvegarde

```bash
.venv/Scripts/python.exe -c "from app.sauvegarde import verifier_sauvegarde; print(len(verifier_sauvegarde('backups/mon_fichier.dump')), 'entrees')"
# ou directement :
pg_restore --list backups/dataflow_etl_AAAAMMJJ_HHMMSS.dump
```

### Planification quotidienne (RPO 24 h)

- **Windows** : Planificateur de tâches, action quotidienne à 02:00 exécutant
  `C:\...\DataFlow-ETL\.venv\Scripts\python.exe scripts/backup_db.py --dossier D:/sauvegardes`,
  dossier de départ = racine du projet.
- **Linux/cron** : `0 2 * * * cd /chemin/DataFlow-ETL && .venv/bin/python scripts/backup_db.py`.
- Conserver au moins 7 sauvegardes quotidiennes et en copier une hors machine.

## Restauration

### Procédure complète (RTO 2 h)

1. **Prévenir et arrêter** l'application (`uvicorn`) et les écritures
   (CLI, tâches planifiées) pendant la fenêtre de maintenance.
2. **Choisir la cible** : nouvelle base vide recommandée (par exemple
   `dataflow_etl_restore`) ou base principale si l'on écrase l'existant.
   Création d'une base dédiée avec un superutilisateur PostgreSQL :

   ```bash
   psql -U postgres -h 127.0.0.1 -p 5432 -d postgres \
     -c "CREATE DATABASE dataflow_etl_restore OWNER dataflow ENCODING 'UTF8';"
   ```

3. **Restaurer** la sauvegarde :

   ```bash
   .venv/Scripts/python.exe scripts/restore_db.py backups/dataflow_etl_AAAAMMJJ_HHMMSS.dump \
     --url "postgresql+psycopg://dataflow:dataflow_local@127.0.0.1:5432/dataflow_etl_restore"
   ```

   Sans `--url`, la cible est celle de `DATAFLOW_DATABASE_URL`. Le script
   vérifie d'abord le sommaire (`pg_restore --list`), puis restaure avec
   `--no-owner --no-privileges --exit-on-error --clean --if-exists`
   (`--sans-nettoyage` pour ne pas supprimer les objets existants).

   Équivalent manuel :

   ```bash
   pg_restore --no-owner --no-privileges --clean --if-exists --exit-on-error \
     --host 127.0.0.1 --port 5432 --username dataflow --dbname dataflow_etl_restore \
     backups/dataflow_etl_AAAAMMJJ_HHMMSS.dump
   ```

4. **Contrôler** :
   - migration attendue : `python -m alembic current` → `0006 (head)` ;
   - compteurs clés : `sales`, `pipeline_runs`, `import_files`, `raw_records`,
     `staged_records`, `rejected_records`, `app_users` ;
   - démarrage de l'API : `GET /health` renvoie `"database": "ok"` ;
   - connexion à `/ui` avec un compte `app_users` puis consultation d'un run et
     export `report.html`.

5. **Basculer** `.env` vers la base restaurée le cas échéant, redémarrer
   l'application et noter l'heure de remise en service (objectif : moins de
   2 h après l'incident).

## Test automatique

`tests/test_backup_restore_db.py` exécute une sauvegarde et une restauration
**réelles** à chaque passage des tests d'intégration :

1. `sauvegarder()` crée un dump dans un dossier temporaire (taille > 0, SHA-256) ;
2. `verifier_sauvegarde()` lit sa table des matières ;
3. `restaurer_dans_schema()` redirige le SQL `pg_restore` de `public` vers un
   schéma temporaire (aucun privilège de création de base requis), compare les
   compteurs de chaque table avec la base source, puis supprime le schéma ;
4. un nom de schéma invalide est refusé.

```bash
.venv/Scripts/python.exe -m pytest tests/test_backup_restore_db.py -q
```

Résultat sur ce PC le 27/12/2026 : sauvegarde de la base de démonstration en
344 ms (244 Ko), restauration complète des tables vérifiée table par table,
schéma temporaire supprimé. Les tests sont ignorés automatiquement si
`pg_dump`, `pg_restore`, `psql` ou PostgreSQL sont absents (ex. runner CI sans
client PostgreSQL).

## Limites connues

- Une sauvegarde `pg_dump` n'inclut pas les rôles globaux PostgreSQL
  (`CREATE ROLE dataflow`) : les recréer avant la restauration sur une machine
  neuve (voir README, section base locale).
- Les fichiers sources importés hors base ne sont pas dans le dump ; le dépôt
  versionne le jeu de démonstration. En production, sauvegarder aussi le dossier
  des fichiers reçus.
- Le script `restore_db.py` exige que la base cible existe déjà et que
  l'utilisateur en soit propriétaire.
