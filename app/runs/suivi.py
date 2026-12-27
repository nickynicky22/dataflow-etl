"""Suivi d'un run : volumes consolidés, logs synthétiques et export CSV des erreurs."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import PipelineRun, RejectedRecord, StagedRecord

COLONNES_CSV_ERREURS: tuple[str, ...] = (
    "id",
    "run_id",
    "file_id",
    "raw_record_id",
    "row_number",
    "rule_code",
    "field_name",
    "raw_value",
    "reason",
    "payload",
)


@dataclass(frozen=True)
class VolumesRun:
    """Volumes consolidés d'un run aux quatre étapes du pipeline."""

    read: int
    valid: int
    rejected: int
    loaded: int

    def to_dict(self) -> dict[str, int]:
        return {
            "read": self.read,
            "valid": self.valid,
            "rejected": self.rejected,
            "loaded": self.loaded,
        }


def volumes_run(session: Session, run: PipelineRun) -> VolumesRun:
    """Calcule les volumes lus, valides, rejetés et chargés d'un run."""
    rapport_qualite: dict[str, Any] = (
        run.quality_report if isinstance(run.quality_report, dict) else {}
    )
    rapport_charge: dict[str, Any] = run.load_report if isinstance(run.load_report, dict) else {}

    rows_valid = int(
        session.scalar(select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run.id))
        or 0
    )
    rows_rejected = int(
        session.scalar(
            select(func.count(func.distinct(RejectedRecord.raw_record_id))).where(
                RejectedRecord.run_id == run.id,
                RejectedRecord.raw_record_id.is_not(None),
            )
        )
        or 0
    )
    rows_read = int(rapport_qualite.get("rows_read", 0) or 0)
    if rows_read == 0:
        rows_read = run.rows_read or (rows_valid + rows_rejected)
    rows_loaded = int(rapport_charge.get("rows_loaded", 0) or 0)
    return VolumesRun(
        read=rows_read,
        valid=rows_valid,
        rejected=rows_rejected,
        loaded=rows_loaded,
    )


def logs_synthetiques(run: PipelineRun) -> list[dict[str, Any]]:
    """Renvoie les logs du run, ou des logs synthétiques s'ils sont absents."""
    if isinstance(run.run_logs, list) and run.run_logs:
        return [dict(entree) for entree in run.run_logs if isinstance(entree, dict)]

    entrees: list[dict[str, Any]] = []
    cree = run.created_at.isoformat() if run.created_at is not None else None
    entrees.append(
        {
            "timestamp": cree,
            "level": "info",
            "event": "run_created",
            "message": f"Run {run.id} créé",
            "correlation_id": run.correlation_id,
        }
    )
    if isinstance(run.quality_report, dict):
        entrees.append(
            {
                "timestamp": run.finished_at.isoformat() if run.finished_at else cree,
                "level": "info",
                "event": "transform",
                "message": (
                    f"Transformation : {run.quality_report.get('rows_valid', 0)} valide(s), "
                    f"{run.quality_report.get('rows_rejected', 0)} rejetée(s)"
                ),
                "correlation_id": run.correlation_id,
            }
        )
    if isinstance(run.load_report, dict):
        entrees.append(
            {
                "timestamp": run.finished_at.isoformat() if run.finished_at else cree,
                "level": "info",
                "event": "load",
                "message": (
                    f"Chargement : {run.load_report.get('rows_loaded', 0)} ligne(s), "
                    f"{run.load_report.get('rows_inserted', 0)} insérée(s)"
                ),
                "correlation_id": run.correlation_id,
            }
        )
    if run.error_message:
        entrees.append(
            {
                "timestamp": run.finished_at.isoformat() if run.finished_at else cree,
                "level": "error",
                "event": "failed",
                "message": run.error_message,
                "correlation_id": run.correlation_id,
            }
        )
    return entrees


def exporter_erreurs_csv(session: Session, run_id: int) -> str:
    """Exporte les rejets d'un run au format CSV (une ligne par règle en échec)."""
    rejets = session.scalars(
        select(RejectedRecord).where(RejectedRecord.run_id == run_id).order_by(RejectedRecord.id)
    ).all()
    tampon = io.StringIO(newline="")
    ecrivain = csv.DictWriter(tampon, fieldnames=COLONNES_CSV_ERREURS, lineterminator="\n")
    ecrivain.writeheader()
    for rejet in rejets:
        charge = rejet.payload if rejet.payload is not None else {}
        ecrivain.writerow(
            {
                "id": rejet.id,
                "run_id": rejet.run_id if rejet.run_id is not None else "",
                "file_id": rejet.file_id,
                "raw_record_id": (rejet.raw_record_id if rejet.raw_record_id is not None else ""),
                "row_number": rejet.row_number if rejet.row_number is not None else "",
                "rule_code": rejet.rule_code or "",
                "field_name": rejet.field_name or "",
                "raw_value": rejet.raw_value or "",
                "reason": rejet.reason,
                "payload": json.dumps(charge, ensure_ascii=False, sort_keys=True, default=str),
            }
        )
    return tampon.getvalue()
