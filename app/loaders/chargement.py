"""Chargement idempotent des lignes stagées vers le modèle en étoile.

Les lignes valides de ``staged_records`` sont chargées dans ``customers`` et
``products`` (SCD2) puis dans ``sales`` (upsert par clé métier), par lots de
5 000 lignes avec une transaction par lot. Une même clé métier avec la même
empreinte n'est pas rechargée, sauf ``force_reprocess``. Le rapport est
enregistré dans ``pipeline_runs.load_report``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.loaders.scd2 import GestionnaireSCD2, HorlogeSCD2
from app.models import DataSource, PipelineRun, Sale, StagedRecord

TAILLE_LOT_PAR_DEFAUT = 5000


class ChargementError(ValueError):
    """Erreur bloquante de chargement (run introuvable, paramètre invalide)."""


@dataclass
class ChargementReport:
    """Rapport de chargement d'un run."""

    run_id: int
    rows_loaded: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    rows_unchanged: int = 0
    customer_versions_created: int = 0
    product_versions_created: int = 0
    batches_processed: int = 0
    force_reprocess: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def scd2_versions_created(self) -> int:
        return self.customer_versions_created + self.product_versions_created

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "rows_loaded": self.rows_loaded,
            "rows_inserted": self.rows_inserted,
            "rows_updated": self.rows_updated,
            "rows_unchanged": self.rows_unchanged,
            "customer_versions_created": self.customer_versions_created,
            "product_versions_created": self.product_versions_created,
            "scd2_versions_created": self.scd2_versions_created,
            "batches_processed": self.batches_processed,
            "force_reprocess": self.force_reprocess,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class VenteChargee:
    """Vente normalisée prête à être chargée dans ``sales``."""

    business_key: str
    source_id: str
    sale_date: date
    quantity: int
    unit_price: Decimal
    amount: Decimal
    currency: str
    customer_key: str
    product_key: str
    row_checksum: str


def _texte_obligatoire(payload: dict[str, Any], cle: str) -> str:
    valeur = payload.get(cle)
    if valeur is None:
        raise ValueError(f"{cle} manquant dans la ligne stagée")
    texte = str(valeur).strip()
    if not texte:
        raise ValueError(f"{cle} vide dans la ligne stagée")
    return texte


def _texte_optionnel(valeur: Any) -> str | None:
    if valeur is None:
        return None
    texte = str(valeur).strip()
    return texte or None


def _parse_date(valeur: Any) -> date:
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    if isinstance(valeur, str):
        return date.fromisoformat(valeur.strip())
    raise ValueError(f"Date invalide : {valeur!r}")


def _parse_entier(valeur: Any, nom: str) -> int:
    if isinstance(valeur, bool) or valeur is None:
        raise ValueError(f"{nom} invalide : {valeur!r}")
    if isinstance(valeur, int):
        return valeur
    try:
        return int(str(valeur).strip())
    except ValueError as exc:
        raise ValueError(f"{nom} invalide : {valeur!r}") from exc


def _parse_decimal(valeur: Any, nom: str) -> Decimal:
    if valeur is None:
        raise ValueError(f"{nom} manquant")
    try:
        return Decimal(str(valeur).strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{nom} invalide : {valeur!r}") from exc


def _checksum_vente(vente: VenteChargee) -> str:
    contenu = {
        "business_key": vente.business_key,
        "sale_date": vente.sale_date.isoformat(),
        "quantity": vente.quantity,
        "unit_price": str(vente.unit_price),
        "amount": str(vente.amount),
        "currency": vente.currency,
        "customer_key": vente.customer_key,
        "product_key": vente.product_key,
    }
    serialise = json.dumps(contenu, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialise.encode("utf-8")).hexdigest()


def extraire_vente(payload: dict[str, Any]) -> VenteChargee:
    """Construit une vente typée et son empreinte depuis un payload stagé."""
    transaction_id = _texte_obligatoire(payload, "transaction_id")
    source_id = _texte_obligatoire(payload, "source_id")
    sale_date = _parse_date(payload.get("sale_date"))
    quantity = _parse_entier(payload.get("quantity"), "quantity")
    unit_price = _parse_decimal(payload.get("unit_price"), "unit_price")
    montant_brut = payload.get("amount")
    if montant_brut is None or (isinstance(montant_brut, str) and not montant_brut.strip()):
        amount = (Decimal(quantity) * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    else:
        amount = _parse_decimal(montant_brut, "amount")
    currency = _texte_obligatoire(payload, "currency").upper()
    client = payload.get("client")
    produit = payload.get("product")
    client_dict = client if isinstance(client, dict) else {}
    produit_dict = produit if isinstance(produit, dict) else {}
    customer_key = _texte_optionnel(client_dict.get("customer_key")) or _texte_obligatoire(
        payload, "customer_key"
    )
    product_key = _texte_optionnel(produit_dict.get("product_key")) or _texte_obligatoire(
        payload, "product_key"
    )
    vente = VenteChargee(
        business_key=f"{source_id}:{transaction_id}",
        source_id=source_id,
        sale_date=sale_date,
        quantity=quantity,
        unit_price=unit_price,
        amount=amount,
        currency=currency,
        customer_key=customer_key,
        product_key=product_key,
        row_checksum="",
    )
    return replace(vente, row_checksum=_checksum_vente(vente))


def _assurer_source(
    session: Session,
    source_id: str,
    sources_verifiees: set[str],
    run_id: int,
) -> None:
    if source_id in sources_verifiees:
        return
    existante = session.scalar(select(DataSource).where(DataSource.name == source_id))
    if existante is None:
        session.add(
            DataSource(
                name=source_id,
                source_type="file",
                description=f"Source créée au chargement du run {run_id}",
            )
        )
        session.flush()
    sources_verifiees.add(source_id)


def _mettre_a_jour_vente(existante: Sale, vente: VenteChargee, run_id: int) -> None:
    existante.source_id = vente.source_id
    existante.run_id = run_id
    existante.sale_date = vente.sale_date
    existante.quantity = vente.quantity
    existante.unit_price = vente.unit_price
    existante.amount = vente.amount
    existante.currency = vente.currency
    existante.customer_key = vente.customer_key
    existante.product_key = vente.product_key
    existante.row_checksum = vente.row_checksum
    existante.loaded_at = datetime.now(UTC)


def _finaliser_run(session: Session, run_id: int, rapport: ChargementReport) -> None:
    run = session.get(PipelineRun, run_id)
    if run is None:  # pragma: no cover - le run a déjà été vérifié
        return
    run.load_report = rapport.to_dict()
    if run.started_at is None:
        run.started_at = datetime.now(UTC)
    run.finished_at = datetime.now(UTC)
    if run.status in {"pending", "running"}:
        run.status = "success"
    session.commit()


def _marquer_echec(
    session: Session,
    run_id: int,
    message: str,
    rapport: ChargementReport,
) -> None:
    run = session.get(PipelineRun, run_id)
    if run is not None:
        run.status = "failed"
        run.error_message = message
        run.load_report = rapport.to_dict()
        if run.started_at is None:
            run.started_at = datetime.now(UTC)
        run.finished_at = datetime.now(UTC)
        session.commit()


def charger_run(
    session: Session,
    run_id: int,
    *,
    batch_size: int = TAILLE_LOT_PAR_DEFAUT,
) -> ChargementReport:
    """Charge les lignes valides d'un run vers ``customers``, ``products`` et ``sales``.

    Chaque lot est traité dans sa propre transaction. En cas d'erreur, le lot
    en cours est annulé, le run passe au statut ``failed`` et le rapport
    contient le message d'erreur ; les lots déjà validés restent chargés.
    """
    if batch_size <= 0:
        raise ChargementError("batch_size doit être strictement positif")
    run = session.get(PipelineRun, run_id)
    if run is None:
        raise ChargementError(f"pipeline_run introuvable : {run_id}")

    rapport = ChargementReport(run_id=run_id, force_reprocess=run.force_reprocess)
    ids_stagees = list(
        session.scalars(
            select(StagedRecord.id)
            .where(
                StagedRecord.run_id == run_id,
                StagedRecord.is_valid.is_(True),
                StagedRecord.entity_type == "sale",
            )
            .order_by(StagedRecord.id)
        ).all()
    )
    horloge = HorlogeSCD2()
    gestionnaire = GestionnaireSCD2(session, horloge)
    sources_verifiees: set[str] = set()

    lots = [
        ids_stagees[debut : debut + batch_size] for debut in range(0, len(ids_stagees), batch_size)
    ]
    for lot in lots:
        avant = (
            rapport.rows_loaded,
            rapport.rows_inserted,
            rapport.rows_updated,
            rapport.rows_unchanged,
            rapport.customer_versions_created,
            rapport.product_versions_created,
        )
        try:
            lignes = session.scalars(
                select(StagedRecord).where(StagedRecord.id.in_(lot)).order_by(StagedRecord.id)
            ).all()
            for stage in lignes:
                payload: dict[str, Any] = stage.payload if isinstance(stage.payload, dict) else {}
                vente = extraire_vente(payload)
                _assurer_source(session, vente.source_id, sources_verifiees, run_id)
                if gestionnaire.appliquer_client(payload):
                    rapport.customer_versions_created += 1
                if gestionnaire.appliquer_produit(payload):
                    rapport.product_versions_created += 1
                existante = session.scalar(
                    select(Sale).where(Sale.business_key == vente.business_key)
                )
                if existante is None:
                    session.add(
                        Sale(
                            business_key=vente.business_key,
                            row_checksum=vente.row_checksum,
                            source_id=vente.source_id,
                            run_id=run_id,
                            sale_date=vente.sale_date,
                            quantity=vente.quantity,
                            unit_price=vente.unit_price,
                            amount=vente.amount,
                            currency=vente.currency,
                            customer_key=vente.customer_key,
                            product_key=vente.product_key,
                            loaded_at=datetime.now(UTC),
                        )
                    )
                    rapport.rows_inserted += 1
                elif existante.row_checksum == vente.row_checksum and not rapport.force_reprocess:
                    rapport.rows_unchanged += 1
                else:
                    _mettre_a_jour_vente(existante, vente, run_id)
                    rapport.rows_updated += 1
                rapport.rows_loaded += 1
            session.commit()
            rapport.batches_processed += 1
        except (SQLAlchemyError, ValueError, KeyError, TypeError) as exc:
            session.rollback()
            (
                rapport.rows_loaded,
                rapport.rows_inserted,
                rapport.rows_updated,
                rapport.rows_unchanged,
                rapport.customer_versions_created,
                rapport.product_versions_created,
            ) = avant
            gestionnaire.reinitialiser_cache()
            sources_verifiees.clear()
            message = f"Échec du lot {rapport.batches_processed + 1} : {exc}"
            rapport.errors.append(message)
            _marquer_echec(session, run_id, message, rapport)
            return rapport

    _finaliser_run(session, run_id, rapport)
    return rapport
