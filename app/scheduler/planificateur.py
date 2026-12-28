"""Tâche planifiée du pipeline complet (APScheduler, V2 semaine 1).

La tâche porte un identifiant stable et ``replace_existing`` : la réinstaller
au démarrage ne crée jamais de doublon. Chaque déclenchement passe par
:func:`app.runs.execution.executer_run_complet`, donc par le verrou commun :
deux runs ne peuvent pas tourner en même temps.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from apscheduler.job import Job
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.db.session import get_session_factory
from app.exports import ExportError, exporter_stockmind
from app.retention import purger_retention
from app.runs.execution import RunDejaEnCoursError, RunExecutionError, executer_run_complet

ID_TACHE = "dataflow-run-planifie"
ID_TACHE_RETENTION = "dataflow-retention-nettoyage"
logger = logging.getLogger("app.scheduler")


def executer_run_planifie() -> None:
    """Lance le run complet du fichier configuré, à l'heure planifiée."""
    settings = get_settings()
    session = get_session_factory()()
    try:
        resultat = executer_run_complet(
            session,
            settings.scheduler_input_path,
            pipeline_nom=settings.scheduler_pipeline,
            source_nom=settings.scheduler_source,
            origine="planifie",
            batch_size=settings.scheduler_batch_size,
        )
        logger.info(
            "Run planifié terminé",
            extra={"event": "scheduled_run", "run_id": resultat.run_id},
        )
        if settings.stockmind_export_enabled:
            try:
                export = exporter_stockmind(
                    session,
                    resultat.run_id,
                    racine=settings.stockmind_export_path,
                )
                logger.info(
                    "Export StockMind-AI écrit : %s (%d ligne(s))",
                    export.dossier,
                    export.total_lignes,
                    extra={
                        "event": "stockmind_export",
                        "run_id": resultat.run_id,
                        "path": str(export.dossier),
                    },
                )
            except (ExportError, OSError, SQLAlchemyError) as exc:
                logger.error(
                    "Export StockMind-AI en échec pour le run %s : %s",
                    resultat.run_id,
                    exc,
                    extra={"event": "stockmind_export_failed", "run_id": resultat.run_id},
                )
    except RunDejaEnCoursError as exc:
        logger.warning("Run planifié refusé : %s", exc, extra={"event": "scheduled_run_refused"})
    except RunExecutionError as exc:
        logger.error(
            "Run planifié en échec : %s",
            exc,
            extra={"event": "scheduled_run_failed", "run_id": exc.run_id},
        )
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error(
            "Run planifié en échec (base) : %s", exc, extra={"event": "scheduled_run_failed"}
        )
    finally:
        session.close()


def executer_nettoyage_retention() -> None:
    """Purge les données plus anciennes que les durées configurées."""
    settings = get_settings()
    if not settings.retention_enabled:
        return
    session = get_session_factory()()
    try:
        rapport = purger_retention(
            session,
            jours_fichiers=settings.retention_import_files_days,
            jours_lignes_brutes=settings.retention_raw_records_days,
            jours_runs=settings.retention_runs_days,
        )
        logger.info(
            "Rétention appliquée : %d run(s), %d fichier(s), %d ligne(s) brute(s) supprimé(s)",
            rapport.runs_supprimes,
            rapport.fichiers_supprimes,
            rapport.lignes_brutes_supprimees,
            extra={"event": "retention_cleanup"},
        )
    except SQLAlchemyError as exc:
        session.rollback()
        logger.error("Rétention en échec : %s", exc, extra={"event": "retention_cleanup_failed"})
    finally:
        session.close()


def installer_tache(
    planificateur: BackgroundScheduler,
    settings: Settings,
    *,
    tache: Callable[[], None] | None = None,
) -> Job:
    """Installe la tâche cron à identifiant stable (remplace l'existante)."""
    return planificateur.add_job(
        tache or executer_run_planifie,
        trigger=CronTrigger(
            hour=settings.scheduler_hour,
            minute=settings.scheduler_minute,
            timezone=settings.scheduler_timezone,
        ),
        id=ID_TACHE,
        name="Run DataFlow planifié",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )


def installer_tache_retention(
    planificateur: BackgroundScheduler,
    settings: Settings,
    *,
    tache: Callable[[], None] | None = None,
) -> Job:
    """Installe la tâche quotidienne de rétention (identifiant stable)."""
    return planificateur.add_job(
        tache or executer_nettoyage_retention,
        trigger=CronTrigger(
            hour=settings.retention_hour,
            minute=settings.retention_minute,
            timezone=settings.scheduler_timezone,
        ),
        id=ID_TACHE_RETENTION,
        name="Rétention DataFlow",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )


def construire_planificateur(
    settings: Settings,
    *,
    tache: Callable[[], None] | None = None,
    tache_retention: Callable[[], None] | None = None,
) -> BackgroundScheduler:
    """Construit un planificateur en mémoire avec les tâches installées."""
    planificateur = BackgroundScheduler(timezone=settings.scheduler_timezone)
    installer_tache(planificateur, settings, tache=tache)
    if settings.retention_enabled:
        installer_tache_retention(planificateur, settings, tache=tache_retention)
    return planificateur


def demarrer_planificateur(settings: Settings) -> BackgroundScheduler | None:
    """Démarre le planificateur si activé ; renvoie ``None`` sinon.

    L'environnement ``ci`` et les tests ne démarrent aucun thread de fond.
    """
    if not settings.scheduler_enabled or settings.environment == "ci":
        return None
    planificateur = construire_planificateur(settings)
    planificateur.start()
    logger.info(
        "Planificateur démarré : run quotidien à %02d:%02d (%s)",
        settings.scheduler_hour,
        settings.scheduler_minute,
        settings.scheduler_timezone,
        extra={"event": "scheduler_started"},
    )
    return planificateur


def arreter_planificateur(planificateur: BackgroundScheduler | None) -> None:
    """Arrête proprement le planificateur s'il tourne."""
    if planificateur is not None and planificateur.running:
        planificateur.shutdown(wait=False)
        logger.info("Planificateur arrêté", extra={"event": "scheduler_stopped"})
