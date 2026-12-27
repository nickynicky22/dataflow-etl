"""Journal synthétique d'un run (événements horodatés dans ``pipeline_runs``).

Chaque étape du pipeline ajoute une entrée concise dans ``pipeline_runs.run_logs``
avec le ``correlation_id`` du run, pour rester lisible côté API et CLI.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.logging_config import get_correlation_id
from app.models import PipelineRun


def ajouter_log_run(
    session: Session,
    run_id: int,
    event: str,
    message: str,
    *,
    level: str = "info",
    details: dict[str, Any] | None = None,
) -> None:
    """Ajoute une entrée de journal synthétique au run, sans valider la transaction."""
    run = session.get(PipelineRun, run_id)
    if run is None:
        return
    entrees = list(run.run_logs) if isinstance(run.run_logs, list) else []
    entree: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "level": level,
        "event": event,
        "message": message,
        "correlation_id": run.correlation_id or get_correlation_id(),
    }
    if details:
        entree["details"] = details
    entrees.append(entree)
    run.run_logs = entrees
