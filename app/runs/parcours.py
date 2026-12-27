"""Parcours visuel d'une donnée : vente ou ligne brute jusqu'à la source.

Réutilise :func:`app.runs.lignee.lignee_vente` pour la recherche de la chaîne,
puis charge les objets utiles (fichier, brut, staging, rejets, run, versions
SCD2) pour l'affichage. Aucun calcul de lignée n'est dupliqué.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Customer,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    RawRecord,
    RejectedRecord,
    Sale,
    StagedRecord,
)
from app.runs.lignee import lignee_vente


@dataclass
class ParcoursDonnee:
    """Chaîne complète d'une donnée, avec les objets chargés pour l'affichage."""

    sale: Sale | None = None
    brut: RawRecord | None = None
    fichier: ImportFile | None = None
    staged: StagedRecord | None = None
    rejets: list[RejectedRecord] = field(default_factory=list)
    run: PipelineRun | None = None
    pipeline: Pipeline | None = None
    client_versions: list[Customer] = field(default_factory=list)
    produit_versions: list[Product] = field(default_factory=list)

    @property
    def business_key(self) -> str | None:
        return self.sale.business_key if self.sale is not None else None

    @property
    def est_valide(self) -> bool:
        return self.sale is not None and self.staged is not None

    @property
    def est_rejetee(self) -> bool:
        return bool(self.rejets) and self.staged is None


def _charger_depuis_brut(session: Session, brut: RawRecord) -> ParcoursDonnee:
    fichier = session.get(ImportFile, brut.file_id)
    staged = session.scalar(select(StagedRecord).where(StagedRecord.raw_record_id == brut.id))
    rejets = list(
        session.scalars(
            select(RejectedRecord)
            .where(RejectedRecord.raw_record_id == brut.id)
            .order_by(RejectedRecord.id)
        ).all()
    )
    sale = (
        session.scalar(select(Sale).where(Sale.staged_record_id == staged.id)) if staged else None
    )
    run = session.get(PipelineRun, staged.run_id) if staged and staged.run_id else None
    if run is None and fichier is not None and fichier.run_id is not None:
        run = session.get(PipelineRun, fichier.run_id)
    if sale is None and staged is not None:
        payload: dict[str, Any] = staged.payload if isinstance(staged.payload, dict) else {}
        source_id = payload.get("source_id")
        transaction_id = payload.get("transaction_id")
        if isinstance(source_id, str) and isinstance(transaction_id, str):
            sale = session.scalar(
                select(Sale).where(Sale.business_key == f"{source_id}:{transaction_id}")
            )
    pipeline = session.get(Pipeline, run.pipeline_id) if run is not None else None
    client_versions: list[Customer] = []
    produit_versions: list[Product] = []
    if sale is not None:
        client_versions = list(
            session.scalars(
                select(Customer)
                .where(Customer.customer_key == sale.customer_key)
                .order_by(Customer.version)
            ).all()
        )
        produit_versions = list(
            session.scalars(
                select(Product)
                .where(Product.product_key == sale.product_key)
                .order_by(Product.version)
            ).all()
        )
    return ParcoursDonnee(
        sale=sale,
        brut=brut,
        fichier=fichier,
        staged=staged,
        rejets=rejets,
        run=run,
        pipeline=pipeline,
        client_versions=client_versions,
        produit_versions=produit_versions,
    )


def construire_parcours_vente(session: Session, business_key: str) -> ParcoursDonnee | None:
    """Construit le parcours d'une vente à partir de la lignée simple existante."""
    lignee = lignee_vente(session, business_key)
    if lignee is None:
        return None
    sale = session.scalar(select(Sale).where(Sale.business_key == business_key))
    if sale is None:  # pragma: no cover - lignee_vente vient de vérifier
        return None
    brut_info = lignee.get("raw_record")
    if isinstance(brut_info, dict) and brut_info.get("id") is not None:
        brut = session.get(RawRecord, int(brut_info["id"]))
        if brut is not None:
            return _charger_depuis_brut(session, brut)
    # Données de lignée supprimées (rétention) : on garde la vente et son run.
    run = session.get(PipelineRun, sale.run_id) if sale.run_id is not None else None
    pipeline = session.get(Pipeline, run.pipeline_id) if run is not None else None
    client_versions = list(
        session.scalars(
            select(Customer)
            .where(Customer.customer_key == sale.customer_key)
            .order_by(Customer.version)
        ).all()
    )
    produit_versions = list(
        session.scalars(
            select(Product).where(Product.product_key == sale.product_key).order_by(Product.version)
        ).all()
    )
    return ParcoursDonnee(
        sale=sale,
        run=run,
        pipeline=pipeline,
        client_versions=client_versions,
        produit_versions=produit_versions,
    )


def construire_parcours_brut(session: Session, raw_id: int) -> ParcoursDonnee | None:
    """Construit le parcours d'une ligne brute (validée ou rejetée)."""
    brut = session.get(RawRecord, raw_id)
    if brut is None:
        return None
    return _charger_depuis_brut(session, brut)
