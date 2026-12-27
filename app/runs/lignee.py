"""Lignée simple d'une vente : ligne métier → staging → brut → run → fichier source."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ImportFile, PipelineRun, RawRecord, Sale, StagedRecord


def _trouver_staged(session: Session, sale: Sale) -> StagedRecord | None:
    if sale.staged_record_id is not None:
        stage = session.get(StagedRecord, sale.staged_record_id)
        if stage is not None:
            return stage
    if sale.run_id is None:
        return None
    transaction_id = (
        sale.business_key.split(":", 1)[1] if ":" in sale.business_key else sale.business_key
    )
    candidats = session.scalars(
        select(StagedRecord).where(StagedRecord.run_id == sale.run_id).order_by(StagedRecord.id)
    ).all()
    for candidat in candidats:
        payload: dict[str, Any] = candidat.payload if isinstance(candidat.payload, dict) else {}
        if (
            payload.get("source_id") == sale.source_id
            and payload.get("transaction_id") == transaction_id
        ):
            return candidat
    return None


def lignee_vente(session: Session, business_key: str) -> dict[str, Any] | None:
    """Remonte d'une ligne métier à son brut, son run et son fichier source."""
    sale = session.scalar(select(Sale).where(Sale.business_key == business_key))
    if sale is None:
        return None

    stage = _trouver_staged(session, sale)
    brut = session.get(RawRecord, stage.raw_record_id) if stage is not None else None
    fichier = session.get(ImportFile, brut.file_id) if brut is not None else None
    run = session.get(PipelineRun, sale.run_id) if sale.run_id is not None else None

    return {
        "sale": {
            "id": sale.id,
            "business_key": sale.business_key,
            "source_id": sale.source_id,
            "run_id": sale.run_id,
            "sale_date": sale.sale_date.isoformat(),
            "amount": str(sale.amount),
            "currency": sale.currency,
            "customer_key": sale.customer_key,
            "product_key": sale.product_key,
            "row_checksum": sale.row_checksum,
        },
        "staged_record": (
            {
                "id": stage.id,
                "raw_record_id": stage.raw_record_id,
                "file_id": stage.file_id,
                "run_id": stage.run_id,
                "row_number": stage.row_number,
                "entity_type": stage.entity_type,
            }
            if stage is not None
            else None
        ),
        "raw_record": (
            {
                "id": brut.id,
                "file_id": brut.file_id,
                "row_number": brut.row_number,
                "row_checksum": brut.row_checksum,
            }
            if brut is not None
            else None
        ),
        "run": (
            {
                "id": run.id,
                "pipeline_id": run.pipeline_id,
                "status": run.status,
                "correlation_id": run.correlation_id,
                "started_at": run.started_at.isoformat() if run.started_at else None,
                "finished_at": run.finished_at.isoformat() if run.finished_at else None,
            }
            if run is not None
            else None
        ),
        "source_file": (
            {
                "id": fichier.id,
                "filename": fichier.filename,
                "extension": fichier.extension,
                "checksum_sha256": fichier.checksum_sha256,
                "status": fichier.status,
                "imported_at": fichier.imported_at.isoformat() if fichier.imported_at else None,
            }
            if fichier is not None
            else None
        ),
    }
