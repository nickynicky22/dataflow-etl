"""Import de fichiers CSV/XLSX vers la zone brute PostgreSQL.

Calcule le checksum SHA-256 du fichier pour éviter les doublons, insère les
lignes valides dans ``raw_records`` et les lignes rejetées dans
``rejected_records``, puis renvoie un rapport d'import détaillé.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.extractors.file_reader import (
    COLONNES_SOURCE,
    calculer_checksum,
    checksum_ligne,
    controler_fichier,
    lire_fichier,
)
from app.models import ImportFile, RawRecord, RejectedRecord
from app.runs.journal import ajouter_log_run

StatutImport = Literal["imported", "duplicate", "rejected"]


@dataclass
class ImportReport:
    """Rapport lisible d'un import de fichier."""

    filename: str
    checksum_sha256: str
    status: StatutImport
    file_id: int | None = None
    rows_read: int = 0
    rows_inserted: int = 0
    rows_rejected: int = 0
    rejections: list[dict[str, Any]] = field(default_factory=list)
    columns_detected: list[str] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None
    sheet_name: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convertit le rapport en dictionnaire sérialisable."""
        return {
            "filename": self.filename,
            "checksum_sha256": self.checksum_sha256,
            "status": self.status,
            "file_id": self.file_id,
            "rows_read": self.rows_read,
            "rows_inserted": self.rows_inserted,
            "rows_rejected": self.rows_rejected,
            "rejections": list(self.rejections),
            "columns_detected": list(self.columns_detected),
            "missing_columns": list(self.missing_columns),
            "encoding": self.encoding,
            "delimiter": self.delimiter,
            "sheet_name": self.sheet_name,
            "message": self.message,
        }


def import_file(
    chemin: Path | str,
    session: Session,
    *,
    expected_columns: Sequence[str] = COLONNES_SOURCE,
    sheet_name: str | None = None,
    run_id: int | None = None,
) -> ImportReport:
    """Importe un fichier CSV ou XLSX dans la zone brute.

    Raises:
        FileImportError: extension, taille ou encodage bloquant le chargement.
    """
    fichier = Path(chemin)
    extension = controler_fichier(fichier)
    taille = fichier.stat().st_size
    checksum = calculer_checksum(fichier)

    existant = session.scalar(select(ImportFile).where(ImportFile.checksum_sha256 == checksum))
    if existant is not None:
        rejets_existants = session.scalars(
            select(RejectedRecord).where(RejectedRecord.file_id == existant.id)
        ).all()
        if run_id is not None:
            ajouter_log_run(
                session,
                run_id,
                "import",
                f"Fichier déjà importé : {fichier.name} (même empreinte SHA-256)",
                details={"filename": fichier.name, "status": "duplicate", "file_id": existant.id},
            )
            session.commit()
        return ImportReport(
            filename=fichier.name,
            checksum_sha256=checksum,
            status="duplicate",
            file_id=existant.id,
            rows_read=existant.rows_read,
            rows_inserted=0,
            rows_rejected=existant.rows_rejected,
            rejections=[
                {
                    "row_number": rejet.row_number,
                    "rule_code": rejet.rule_code,
                    "reason": rejet.reason,
                }
                for rejet in rejets_existants
            ],
            columns_detected=list(existant.columns_detected),
            encoding=existant.encoding,
            delimiter=existant.delimiter,
            sheet_name=existant.sheet_name,
            message="Fichier déjà importé : même empreinte SHA-256, aucun rechargement",
        )

    parsed = lire_fichier(fichier, expected_columns, sheet_name)
    if parsed.missing_columns:
        raison = "Colonnes obligatoires manquantes : " + ", ".join(parsed.missing_columns)
        fichier_db = ImportFile(
            run_id=run_id,
            checksum_sha256=checksum,
            filename=fichier.name,
            extension=extension,
            size_bytes=taille,
            encoding=parsed.encoding,
            delimiter=parsed.delimiter,
            sheet_name=parsed.sheet_name,
            status="rejected",
            rows_read=0,
            rows_inserted=0,
            rows_rejected=0,
            columns_detected=parsed.columns,
        )
        session.add(fichier_db)
        session.flush()
        session.add(
            RejectedRecord(
                file_id=fichier_db.id,
                row_number=None,
                rule_code="IMPORT_COLONNES",
                reason=raison,
                payload={"colonnes_detectees": parsed.columns},
            )
        )
        if run_id is not None:
            ajouter_log_run(
                session,
                run_id,
                "import",
                f"Fichier rejeté : {fichier.name} ({raison})",
                level="warning",
                details={"filename": fichier.name, "status": "rejected"},
            )
        session.commit()
        return ImportReport(
            filename=fichier.name,
            checksum_sha256=checksum,
            status="rejected",
            file_id=fichier_db.id,
            rows_read=0,
            rows_inserted=0,
            rows_rejected=0,
            rejections=[{"row_number": None, "rule_code": "IMPORT_COLONNES", "reason": raison}],
            columns_detected=parsed.columns,
            missing_columns=parsed.missing_columns,
            encoding=parsed.encoding,
            delimiter=parsed.delimiter,
            sheet_name=parsed.sheet_name,
            message=raison,
        )

    fichier_db = ImportFile(
        run_id=run_id,
        checksum_sha256=checksum,
        filename=fichier.name,
        extension=extension,
        size_bytes=taille,
        encoding=parsed.encoding,
        delimiter=parsed.delimiter,
        sheet_name=parsed.sheet_name,
        status="imported",
        rows_read=parsed.rows_read,
        rows_inserted=len(parsed.rows),
        rows_rejected=len(parsed.rejected),
        columns_detected=parsed.columns,
    )
    session.add(fichier_db)
    session.flush()

    for numero, ligne in parsed.rows:
        session.add(
            RawRecord(
                file_id=fichier_db.id,
                row_number=numero,
                row_checksum=checksum_ligne(ligne),
                payload=ligne,
            )
        )
    rejets: list[dict[str, Any]] = []
    for rejet in parsed.rejected:
        session.add(
            RejectedRecord(
                file_id=fichier_db.id,
                row_number=rejet.row_number,
                rule_code=rejet.rule_code,
                reason=rejet.reason,
                payload=rejet.payload,
            )
        )
        rejets.append(
            {
                "row_number": rejet.row_number,
                "rule_code": rejet.rule_code,
                "reason": rejet.reason,
            }
        )
    if not parsed.rows and parsed.rejected:
        fichier_db.status = "rejected"
    if run_id is not None:
        ajouter_log_run(
            session,
            run_id,
            "import",
            (
                f"Import de {fichier.name} : {len(parsed.rows)} ligne(s) brute(s), "
                f"{len(parsed.rejected)} rejet(s) structurel(s)"
            ),
            details={
                "filename": fichier.name,
                "file_id": fichier_db.id,
                "rows_inserted": len(parsed.rows),
                "rows_rejected": len(parsed.rejected),
            },
        )
    session.commit()

    return ImportReport(
        filename=fichier.name,
        checksum_sha256=checksum,
        status="imported" if parsed.rows else "rejected",
        file_id=fichier_db.id,
        rows_read=parsed.rows_read,
        rows_inserted=len(parsed.rows),
        rows_rejected=len(parsed.rejected),
        rejections=rejets,
        columns_detected=parsed.columns,
        missing_columns=[],
        encoding=parsed.encoding,
        delimiter=parsed.delimiter,
        sheet_name=parsed.sheet_name,
        message=(f"{len(parsed.rows)} ligne(s) importée(s), {len(parsed.rejected)} rejetée(s)"),
    )
