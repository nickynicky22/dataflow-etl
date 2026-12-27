"""Transformation d'un run : raw_records → staged_records ou rejected_records.

Applique les règles qualité Q1 à Q10, normalise et valide avec Pydantic, puis
enregistre les indicateurs dans le rapport du run. Relancer la transformation
d'un run est idempotent : les lignes déjà transformées sont ignorées.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging_config import get_correlation_id
from app.models import ImportFile, PipelineRun, RawRecord, RejectedRecord, StagedRecord
from app.quality.indicateurs import QualityIndicators, calculer_indicateurs
from app.quality.rules import ContexteQualite, Regle, ResultatRegle, evaluer_ligne
from app.runs.journal import ajouter_log_run
from app.transform.models import ClientNormalise, ProduitNormalise, SaleNormalise

TAILLE_LOT_REQUETE = 5000


class TransformationError(ValueError):
    """Erreur bloquante de transformation (run introuvable, etc.)."""


@dataclass
class TransformationReport:
    """Rapport de transformation d'un run."""

    run_id: int
    rows_read: int = 0
    rows_valid: int = 0
    rows_rejected: int = 0
    rows_skipped: int = 0
    indicators: QualityIndicators | None = None
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "rows_read": self.rows_read,
            "rows_valid": self.rows_valid,
            "rows_rejected": self.rows_rejected,
            "rows_skipped": self.rows_skipped,
            "indicators": self.indicators.to_dict() if self.indicators else None,
            "errors": list(self.errors),
        }


def _valeur_texte(valeur: Any) -> str | None:
    if valeur is None:
        return None
    return str(valeur)


def _motif_validation(exc: ValidationError) -> tuple[str, str]:
    """Renvoie (champ fautif, message lisible) pour une erreur Pydantic."""
    erreurs = exc.errors()
    if not erreurs:
        return "ligne", "Validation typée échouée"
    premiere = erreurs[0]
    localisation = premiere.get("loc") or ("ligne",)
    champ = str(localisation[0])
    details = []
    for erreur in erreurs:
        loc = ".".join(str(partie) for partie in (erreur.get("loc") or ()))
        details.append(f"{loc}: {erreur.get('msg', 'valeur invalide')}")
    return champ, "Validation typée échouée : " + "; ".join(details)


def _cles_deja_stagees(session: Session, run_id: int) -> set[tuple[str, str]]:
    cles: set[tuple[str, str]] = set()
    stagees = session.scalars(select(StagedRecord).where(StagedRecord.run_id == run_id)).all()
    for stage in stagees:
        payload = stage.payload
        source_id = payload.get("source_id")
        transaction_id = payload.get("transaction_id")
        if isinstance(source_id, str) and isinstance(transaction_id, str):
            cles.add((source_id, transaction_id))
    return cles


def transformer_run(session: Session, run_id: int) -> TransformationReport:
    """Transforme les lignes brutes d'un run (idempotent).

    Une ligne valide crée un ``staged_records`` ; une ligne invalide crée un
    ``rejected_records`` par règle bloquante en échec avec code, champ, valeur
    brute et motif. Les lignes déjà staged ou rejetées sont ignorées.
    """
    run = session.get(PipelineRun, run_id)
    if run is None:
        raise TransformationError(f"pipeline_run introuvable : {run_id}")

    lignes_brutes = session.scalars(
        select(RawRecord)
        .join(ImportFile, RawRecord.file_id == ImportFile.id)
        .where(ImportFile.run_id == run_id)
        .order_by(RawRecord.id)
    ).all()

    ids_bruts = [ligne.id for ligne in lignes_brutes]
    deja_traites: set[int] = set()
    # Découpage par lots : PostgreSQL limite une requête à 65 535 paramètres.
    for debut in range(0, len(ids_bruts), TAILLE_LOT_REQUETE):
        lot = ids_bruts[debut : debut + TAILLE_LOT_REQUETE]
        deja_traites.update(
            session.scalars(
                select(StagedRecord.raw_record_id).where(StagedRecord.raw_record_id.in_(lot))
            ).all()
        )
        rejets_existants = session.scalars(
            select(RejectedRecord.raw_record_id).where(RejectedRecord.raw_record_id.in_(lot))
        ).all()
        deja_traites.update(
            identifiant for identifiant in rejets_existants if identifiant is not None
        )

    contexte = ContexteQualite(cles_vues=_cles_deja_stagees(session, run_id))
    rapport = TransformationReport(run_id=run_id, rows_read=len(lignes_brutes))

    for brut in lignes_brutes:
        if brut.id in deja_traites:
            rapport.rows_skipped += 1
            continue
        payload: dict[str, Any] = brut.payload if isinstance(brut.payload, dict) else {}
        resultats: list[tuple[Regle, ResultatRegle]] = list(evaluer_ligne(payload, contexte))
        bloquants = [paire for paire in resultats if not paire[1].ok and paire[0].bloquante]
        avertissements = [
            paire for paire in resultats if not paire[1].ok and not paire[0].bloquante
        ]

        if bloquants:
            for regle, resultat in bloquants:
                session.add(
                    RejectedRecord(
                        file_id=brut.file_id,
                        run_id=run.id,
                        raw_record_id=brut.id,
                        row_number=brut.row_number,
                        rule_code=regle.code,
                        field_name=regle.champ,
                        raw_value=_valeur_texte(payload.get(regle.champ)),
                        reason=resultat.message,
                        payload=payload,
                    )
                )
            rapport.rows_rejected += 1
            deja_traites.add(brut.id)
            continue

        try:
            vente = SaleNormalise.model_validate(payload)
            client = ClientNormalise.model_validate(
                {
                    "customer_key": vente.customer_key,
                    "name": vente.customer_name,
                    "country": vente.customer_country,
                }
            )
            produit = ProduitNormalise.model_validate(
                {
                    "product_key": vente.product_key,
                    "name": vente.product_name,
                    "category": vente.product_category,
                }
            )
        except ValidationError as exc:
            champ, message = _motif_validation(exc)
            session.add(
                RejectedRecord(
                    file_id=brut.file_id,
                    run_id=run.id,
                    raw_record_id=brut.id,
                    row_number=brut.row_number,
                    rule_code="VALIDATION",
                    field_name=champ,
                    raw_value=_valeur_texte(payload.get(champ)),
                    reason=message,
                    payload=payload,
                )
            )
            rapport.rows_rejected += 1
            deja_traites.add(brut.id)
            continue

        payload_stage: dict[str, Any] = vente.model_dump(mode="json")
        payload_stage["client"] = client.model_dump(mode="json")
        payload_stage["product"] = produit.model_dump(mode="json")
        alertes = [
            {
                "code": regle.code,
                "label": regle.libelle,
                "field": regle.champ,
                "message": resultat.message,
            }
            for regle, resultat in avertissements
        ]
        session.add(
            StagedRecord(
                raw_record_id=brut.id,
                file_id=brut.file_id,
                run_id=run.id,
                row_number=brut.row_number,
                entity_type="sale",
                payload=payload_stage,
                quality_warnings=alertes,
                is_valid=True,
            )
        )
        rapport.rows_valid += 1
        deja_traites.add(brut.id)

    session.flush()
    indicateurs = calculer_indicateurs(session, run_id)
    if run.correlation_id is None:
        run.correlation_id = get_correlation_id()
    run.rows_read = indicateurs.rows_read
    run.rows_inserted = indicateurs.rows_valid
    run.rows_rejected = indicateurs.rows_rejected
    run.quality_report = indicateurs.to_dict()
    if run.started_at is None:
        run.started_at = datetime.now(UTC)
    run.finished_at = datetime.now(UTC)
    if run.status in {"pending", "running"}:
        run.status = "success"
    ajouter_log_run(
        session,
        run_id,
        "transform",
        (
            f"Transformation terminée : {indicateurs.rows_valid} valide(s), "
            f"{indicateurs.rows_rejected} rejetée(s), {rapport.rows_skipped} ignorée(s)"
        ),
        details={
            "rows_read": indicateurs.rows_read,
            "rows_valid": indicateurs.rows_valid,
            "rows_rejected": indicateurs.rows_rejected,
            "warnings_count": indicateurs.warnings_count,
        },
    )
    session.commit()
    rapport.indicators = indicateurs
    return rapport
