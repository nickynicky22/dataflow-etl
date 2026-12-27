# ADR 0009 — Planificateur intégré, verrou anti-concurrence et origine des runs

## Statut

Accepté — V2, semaine 1.

## Contexte

Le MVP lance les runs à la demande (CLI ou reprise via l'API). La V2 doit
exécuter le pipeline automatiquement, une fois par jour, sans jamais faire
tourner deux runs en parallèle ni créer de tâche en double au redémarrage.
Le suivi doit aussi indiquer d'où vient chaque run.

## Décision

1. **APScheduler 3.x en mémoire** (`app/scheduler/planificateur.py`) : une
   tâche cron quotidienne, heure et minute configurables
   (`DATAFLOW_SCHEDULER_HOUR`, `DATAFLOW_SCHEDULER_MINUTE`,
   `DATAFLOW_SCHEDULER_TIMEZONE`), désactivable par
   `DATAFLOW_SCHEDULER_ENABLED=false`. Défaut raisonnable : 02:00 UTC sur le
   fichier de démonstration `data/demo/sales_dirty.csv`.
2. **Réinstallation sans doublon** : la tâche a un identifiant stable
   (`dataflow-run-planifie`) et `replace_existing=True`. Le planificateur est
   démarré dans le `lifespan` FastAPI et arrêté à l'arrêt du serveur. Aucun
   jobstore externe : la configuration est la source de vérité, et un
   redémarrage réinstalle exactement une tâche.
3. **Verrou anti-concurrence PostgreSQL** (`app/runs/execution.py`) :
   `pg_try_advisory_lock` sur une clé stable, tenu par une connexion dédiée
   pendant tout le run. Le second déclenchement reçoit immédiatement
   `RunDejaEnCoursError` avec un message clair ; le verrou est libéré dans un
   `finally`, et aussi par PostgreSQL si la connexion ou le processus tombe.
   Le verrou est commun à la CLI et à la tâche planifiée, qui partagent
   `executer_run_complet`.
4. **Origine du déclenchement** : colonne `pipeline_runs.trigger_origin`
   (`manuel`, `cli`, `planifie`), migration `0007` réversible, exposée par
   `GET /api/v1/runs` et `/ui/runs`. La valeur est aussi écrite dans le journal
   du run (`run_created`), avec les détails du fichier et du pipeline.
5. **Pas de nouvelle API de déclenchement** : la V2 semaine 1 automatise
   l'exécution, elle n'ouvre pas de route HTTP qui lancerait un run.

## Conséquences

- Le pipeline tourne seul chaque jour, et reste journalisé et rejouable.
- Deux déclenchements simultanés ne peuvent pas doubler le chargement ; le
  refus est explicite et sans effet de bord.
- Le verrou est lié à PostgreSQL : un déploiement multi-processus reste
  protégé. Une base non PostgreSQL demanderait une autre implémentation.
- Le planificateur en mémoire ne rattrape pas les exécutions manquées quand le
  serveur est arrêté ; `misfire_grace_time` couvre un court retard, la reprise
  complète d'un calendrier persistant reste hors périmètre.
