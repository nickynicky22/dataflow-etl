"""Exécution complète d'un run, partagée par la CLI et le planificateur.

Le même chemin de code crée le run, importe le fichier, transforme, charge et
tient un verrou anti-concurrence PostgreSQL (``pg_try_advisory_lock``). Le
verrou est au niveau de la session PostgreSQL : il est libéré explicitement,
et aussi automatiquement si le processus ou la connexion tombe.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, get_args

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.extractors import FileImportError, ImportReport, import_file
from app.loaders import ChargementError, ChargementReport, charger_run
from app.logging_config import get_correlation_id, reset_correlation_id, set_correlation_id
from app.models import DataSource, Pipeline, PipelineRun
from app.runs.journal import ajouter_log_run
from app.transform.pipeline import TransformationError, TransformationReport, transformer_run

Origine = Literal["manuel", "cli", "planifie"]
ORIGINES: tuple[Origine, ...] = get_args(Origine)

# Clé stable du verrou advisory PostgreSQL (aucune collision avec les données).
CLE_VERROU = 0x44465257  # "DFRW"


class RunDejaEnCoursError(RuntimeError):
    """Un autre run tient déjà le verrou : le déclenchement est refusé."""


class RunExecutionError(RuntimeError):
    """Le run a été créé puis a échoué ; ``run_id`` reste consultable."""

    def __init__(self, message: str, *, run_id: int | None = None) -> None:
        super().__init__(message)
        self.run_id = run_id


@dataclass(frozen=True)
class ResultatExecution:
    """Bilan d'un run complet import → transformation → chargement."""

    run_id: int
    status: str
    origine: Origine
    correlation_id: str | None
    pipeline_nom: str
    source_nom: str
    rapport_import: ImportReport
    rapport_transform: TransformationReport
    rapport_charge: ChargementReport

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "pipeline": self.pipeline_nom,
            "source": self.source_nom,
            "status": self.status,
            "origine": self.origine,
            "correlation_id": self.correlation_id,
            "import": self.rapport_import.to_dict(),
            "transform": self.rapport_transform.to_dict(),
            "load": self.rapport_charge.to_dict(),
        }


@contextmanager
def verrou_run(session: Session) -> Iterator[None]:
    """Tient le verrou anti-concurrence d'un run pendant toute son exécution.

    Le verrou repose sur une connexion dédiée et une clé advisory stable. Le
    second déclenchement reçoit :class:`RunDejaEnCoursError` immédiatement, sans
    attendre. Le ``finally`` libère le verrou, y compris quand le run échoue.
    """
    moteur = session.get_bind()
    if not isinstance(moteur, Engine):  # pragma: no cover - session liée à un moteur
        raise RuntimeError("La session doit être liée à un moteur SQLAlchemy")
    with moteur.connect() as connexion:
        obtenu = connexion.execute(
            text("SELECT pg_try_advisory_lock(:cle)"), {"cle": CLE_VERROU}
        ).scalar()
        if not obtenu:
            raise RunDejaEnCoursError(
                "Un run est déjà en cours. Le déclenchement est refusé ; "
                "réessayez quand le run en cours sera terminé."
            )
        try:
            yield
        finally:
            try:
                connexion.execute(text("SELECT pg_advisory_unlock(:cle)"), {"cle": CLE_VERROU})
                connexion.commit()
            except SQLAlchemyError:  # pragma: no cover - libération de secours
                connexion.invalidate()


def _obtenir_pipeline(session: Session, source_nom: str, pipeline_nom: str) -> Pipeline:
    """Retrouve ou crée la source et le pipeline du run."""
    source = session.scalar(select(DataSource).where(DataSource.name == source_nom))
    if source is None:
        source = DataSource(
            name=source_nom,
            source_type="file",
            description="Source créée par l'exécution DataFlow",
        )
        session.add(source)
        session.flush()
    pipeline = session.scalar(select(Pipeline).where(Pipeline.name == pipeline_nom))
    if pipeline is None:
        pipeline = Pipeline(name=pipeline_nom, data_source_id=source.id)
        session.add(pipeline)
        session.flush()
    return pipeline


def _marquer_echec(session: Session, run_id: int, message: str) -> None:
    """Passe le run en échec et journalise le motif (transaction réparée)."""
    session.rollback()
    run = session.get(PipelineRun, run_id)
    if run is None:  # pragma: no cover - le run vient d'être créé
        return
    run.status = "failed"
    run.error_message = message
    run.finished_at = datetime.now(UTC)
    ajouter_log_run(session, run_id, "run_failed", message, level="error")
    session.commit()


def executer_run_complet(
    session: Session,
    fichier: Path | str,
    *,
    pipeline_nom: str,
    source_nom: str,
    origine: Origine,
    correlation_id: str | None = None,
    force_reprocess: bool = False,
    batch_size: int = 5000,
) -> ResultatExecution:
    """Exécute un run complet sous verrou anti-concurrence.

    Raises:
        RunDejaEnCoursError: un autre run tient déjà le verrou.
        RunExecutionError: le run a échoué (fichier, transformation ou chargement).
    """
    if origine not in ORIGINES:
        raise ValueError(f"Origine inconnue : {origine!r} ; attendu : {', '.join(ORIGINES)}")
    chemin = Path(fichier)
    correlation = correlation_id or get_correlation_id() or uuid.uuid4().hex
    jeton = set_correlation_id(correlation)
    try:
        with verrou_run(session):
            pipeline = _obtenir_pipeline(session, source_nom, pipeline_nom)
            run = PipelineRun(
                pipeline_id=pipeline.id,
                status="pending",
                force_reprocess=bool(force_reprocess),
                correlation_id=correlation,
                trigger_origin=origine,
            )
            session.add(run)
            session.commit()
            ajouter_log_run(
                session,
                run.id,
                "run_created",
                f"Run {run.id} créé ({origine}) pour {chemin.name}",
                details={
                    "fichier": str(chemin),
                    "pipeline": pipeline_nom,
                    "origine": origine,
                },
            )
            session.commit()

            try:
                rapport_import = import_file(chemin, session, run_id=run.id)
                rapport_transform = transformer_run(session, run.id)
                rapport_charge = charger_run(session, run.id, batch_size=batch_size)
            except (FileImportError, TransformationError, ChargementError) as exc:
                _marquer_echec(session, run.id, str(exc))
                raise RunExecutionError(str(exc), run_id=run.id) from exc

            return ResultatExecution(
                run_id=run.id,
                status=run.status,
                origine=origine,
                correlation_id=run.correlation_id,
                pipeline_nom=pipeline_nom,
                source_nom=source_nom,
                rapport_import=rapport_import,
                rapport_transform=rapport_transform,
                rapport_charge=rapport_charge,
            )
    finally:
        reset_correlation_id(jeton)
