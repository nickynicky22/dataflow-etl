"""Tests de la rétention automatisée sur PostgreSQL migré (0008)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from app.db.session import build_engine
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    RawRecord,
    Sale,
)
from app.retention import purger_retention
from app.runs.execution import executer_run_complet
from app.runs.lignee import lignee_vente
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT trigger_origin FROM pipeline_runs LIMIT 1"))
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0008) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


@pytest.fixture
def run_avec_vente(session_db: Session, tmp_path: Path) -> Iterator[dict[str, Any]]:
    marque = uuid.uuid4().hex[:8]
    annee = str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)
    cle_client = "CUS-0040"
    cle_produit = "PRD-12"
    source_ligne = "SRC-POS-01"
    pipeline_nom = f"pipeline-retention-{marque}"
    source_nom = f"SRC-RET-{marque}"
    session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session_db.execute(delete(Product).where(Product.product_key == cle_produit))
    session_db.commit()

    fichier = tmp_path / f"retention_{marque}.csv"
    fichier.write_text(
        _entete_csv() + f"TXN-{annee}-000001,{source_ligne},2026-03-04,2,12.50,EUR,"
        f"{cle_client},{cle_produit},Awa Diallo,Sénégal,Sac en coton bio,Accessoires\n",
        encoding="utf-8",
    )
    contexte: dict[str, Any] = {
        "pipeline_nom": pipeline_nom,
        "source_nom": source_nom,
        "source_ligne": source_ligne,
        "cle_client": cle_client,
        "cle_produit": cle_produit,
        "business_key": f"{source_ligne}:TXN-{annee}-000001",
    }
    resultat = executer_run_complet(
        session_db,
        fichier,
        pipeline_nom=pipeline_nom,
        source_nom=source_nom,
        origine="planifie",
        batch_size=10,
    )
    contexte["run_id"] = resultat.run_id
    contexte["checksum"] = resultat.rapport_import.checksum_sha256
    try:
        yield contexte
    finally:
        session_db.rollback()
        session_db.execute(delete(Sale).where(Sale.business_key == contexte["business_key"]))
        session_db.execute(
            delete(ImportFile).where(ImportFile.checksum_sha256 == contexte["checksum"])
        )
        session_db.execute(delete(PipelineRun).where(PipelineRun.id == contexte["run_id"]))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline_nom))
        session_db.execute(delete(DataSource).where(DataSource.name == source_nom))
        session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
        session_db.execute(delete(Product).where(Product.product_key == cle_produit))
        session_db.commit()


def _vieillir(session: Session, contexte: dict[str, Any], jours: int) -> datetime:
    ancien = datetime.now(UTC) - timedelta(days=jours)
    session.execute(
        update(PipelineRun).where(PipelineRun.id == contexte["run_id"]).values(created_at=ancien)
    )
    session.execute(
        update(ImportFile)
        .where(ImportFile.checksum_sha256 == contexte["checksum"])
        .values(imported_at=ancien)
    )
    session.execute(
        update(RawRecord)
        .where(
            RawRecord.file_id.in_(
                select(ImportFile.id).where(ImportFile.checksum_sha256 == contexte["checksum"])
            )
        )
        .values(created_at=ancien)
    )
    session.commit()
    return ancien


def test_retention_garde_la_lignee_d_une_vente_conservee(
    session_db: Session, run_avec_vente: dict[str, Any]
) -> None:
    _vieillir(session_db, run_avec_vente, 400)
    rapport = purger_retention(
        session_db,
        jours_fichiers=90,
        jours_lignes_brutes=30,
        jours_runs=180,
    )
    assert rapport.fichiers_supprimes == 0
    assert rapport.runs_supprimes == 0
    assert rapport.lignes_brutes_supprimees == 0
    assert rapport.fichiers_gardes_pour_lignee >= 1
    assert rapport.runs_gardes_pour_lignee >= 1

    lignee = lignee_vente(session_db, str(run_avec_vente["business_key"]))
    assert lignee is not None
    assert lignee["raw_record"] is not None
    assert lignee["source_file"] is not None
    assert lignee["run"]["id"] == run_avec_vente["run_id"]
    assert lignee["sale"]["run_id"] == run_avec_vente["run_id"]


def test_retention_supprime_fichiers_lignes_et_runs_sans_vente(
    session_db: Session, run_avec_vente: dict[str, Any]
) -> None:
    session_db.execute(delete(Sale).where(Sale.business_key == run_avec_vente["business_key"]))
    session_db.commit()
    _vieillir(session_db, run_avec_vente, 400)

    simulation = purger_retention(
        session_db,
        jours_fichiers=90,
        jours_lignes_brutes=30,
        jours_runs=180,
        appliquer=False,
    )
    assert simulation.fichiers_supprimes >= 1
    assert simulation.lignes_brutes_supprimees >= 1
    assert simulation.runs_supprimes >= 1
    assert simulation.applique is False
    # Rien n'est supprimé en mode audit.
    assert session_db.get(PipelineRun, run_avec_vente["run_id"]) is not None
    assert (
        session_db.scalar(
            select(ImportFile.id).where(ImportFile.checksum_sha256 == run_avec_vente["checksum"])
        )
        is not None
    )

    rapport = purger_retention(
        session_db,
        jours_fichiers=90,
        jours_lignes_brutes=30,
        jours_runs=180,
    )
    assert rapport.fichiers_supprimes >= 1
    assert rapport.runs_supprimes >= 1
    assert rapport.lignes_brutes_supprimees >= 0
    assert rapport.applique is True
    assert session_db.get(PipelineRun, run_avec_vente["run_id"]) is None
    assert (
        session_db.scalar(
            select(ImportFile.id).where(ImportFile.checksum_sha256 == run_avec_vente["checksum"])
        )
        is None
    )

    # Le pipeline et la source restent déclarés, seules les données anciennes partent.
    assert (
        session_db.scalar(
            select(Pipeline.id).where(Pipeline.name == run_avec_vente["pipeline_nom"])
        )
        is not None
    )


def test_retention_supprime_une_ligne_brute_isolee(
    session_db: Session,
) -> None:
    marque = uuid.uuid4().hex[:8]
    checksum = uuid.uuid4().hex * 2
    fichier = ImportFile(
        checksum_sha256=checksum,
        filename=f"isole_{marque}.csv",
        extension=".csv",
        size_bytes=10,
        status="imported",
        rows_read=1,
        rows_inserted=1,
        rows_rejected=0,
    )
    session_db.add(fichier)
    session_db.flush()
    ancien = datetime.now(UTC) - timedelta(days=60)
    brut = RawRecord(
        file_id=fichier.id,
        row_number=2,
        row_checksum=uuid.uuid4().hex * 2,
        payload={"transaction_id": "isole"},
        created_at=ancien,
    )
    session_db.add(brut)
    session_db.commit()
    brut_id = brut.id
    try:
        rapport = purger_retention(
            session_db,
            jours_fichiers=90,
            jours_lignes_brutes=30,
            jours_runs=180,
        )
        assert rapport.lignes_brutes_supprimees >= 1
        assert session_db.get(RawRecord, brut_id) is None
        # Le fichier est récent : il reste en place.
        assert session_db.get(ImportFile, fichier.id) is not None
    finally:
        session_db.rollback()
        session_db.execute(delete(ImportFile).where(ImportFile.checksum_sha256 == checksum))
        session_db.commit()


def test_retention_durée_invalide_refusee(session_db: Session) -> None:
    with pytest.raises(ValueError, match="jours_fichiers"):
        purger_retention(
            session_db,
            jours_fichiers=-1,
            jours_lignes_brutes=30,
            jours_runs=180,
        )
