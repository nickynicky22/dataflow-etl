"""Tests d'intégration de la reprise des lots en échec (service et API)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.api.deps import get_db
from app.db.session import build_engine
from app.extractors import import_file
from app.loaders import ChargementError, charger_run, reprendre_lots
from app.main import create_app
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    RawRecord,
    Sale,
    StagedRecord,
)
from app.transform.pipeline import transformer_run
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from conftest import (
    charger_settings,
    creer_utilisateur_test,
    entetes_basiques,
    supprimer_utilisateur_test,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT correlation_id, run_logs FROM pipeline_runs LIMIT 1"))
            connexion.execute(text("SELECT staged_record_id FROM sales LIMIT 1"))
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0005) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _annee_unique() -> str:
    return str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def _ligne(
    transaction_id: str,
    *,
    customer_key: str = "CUS-0040",
    product_key: str = "PRD-12",
) -> str:
    return (
        f"{transaction_id},SRC-POS-01,2026-03-04,2,10.00,EUR,{customer_key},{product_key},"
        "Client Reprise,France,Produit Reprise,Accessoires"
    )


def _contexte_reprise(
    session: Session, tmp_path: Path, *, correlation_id: str | None = None
) -> dict[str, Any]:
    """Prépare un run dont le lot 2 échoue (ligne stagée invalide)."""
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cle_client = "CUS-0040"
    cle_produit = "PRD-12"
    session.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session.execute(delete(Product).where(Product.product_key == cle_produit))
    session.commit()

    source = DataSource(name=f"SRC-RESUME-{marque}", source_type="file")
    session.add(source)
    session.flush()
    pipeline = Pipeline(name=f"pipeline-resume-{marque}", data_source_id=source.id)
    session.add(pipeline)
    session.flush()
    run = PipelineRun(pipeline_id=pipeline.id, status="pending", correlation_id=correlation_id)
    session.add(run)
    session.commit()

    lignes = [
        _ligne(f"TXN-{annee}-000001"),
        _ligne(f"TXN-{annee}-000002"),
        _ligne(f"TXN-{annee}-000003"),
    ]
    fichier = tmp_path / f"resume_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    rapport_import = import_file(fichier, session, run_id=run.id)
    transformer_run(session, run.id)

    fichier_db = session.scalar(
        select(ImportFile).where(ImportFile.checksum_sha256 == rapport_import.checksum_sha256)
    )
    assert fichier_db is not None
    payload_invalide: dict[str, Any] = {
        "transaction_id": f"TXN-{annee}-000004",
        "source_id": "SRC-POS-01",
        "sale_date": "2026-03-06",
        "quantity": 0,
        "unit_price": "10.00",
        "amount": "0.00",
        "currency": "EUR",
        "customer_key": cle_client,
        "product_key": cle_produit,
        "client": {
            "customer_key": cle_client,
            "name": "Client Reprise",
            "country": "France",
            "hashed_email": None,
        },
        "product": {
            "product_key": cle_produit,
            "name": "Produit Reprise",
            "category": "Accessoires",
            "default_unit_price": None,
        },
    }
    brut = RawRecord(
        file_id=fichier_db.id,
        row_number=99,
        row_checksum="0" * 64,
        payload=payload_invalide,
    )
    session.add(brut)
    session.flush()
    stage_invalide = StagedRecord(
        raw_record_id=brut.id,
        file_id=fichier_db.id,
        run_id=run.id,
        row_number=99,
        entity_type="sale",
        payload=payload_invalide,
        quality_warnings=[],
        is_valid=True,
    )
    session.add(stage_invalide)
    session.commit()

    rapport = charger_run(session, run.id, batch_size=2)
    assert rapport.rows_loaded == 2
    assert rapport.batches_processed == 1
    assert len(rapport.failed_batches) == 1
    return {
        "run_id": run.id,
        "stage_invalide_id": stage_invalide.id,
        "payload_invalide": payload_invalide,
        "cles": [
            f"SRC-POS-01:TXN-{annee}-000001",
            f"SRC-POS-01:TXN-{annee}-000002",
            f"SRC-POS-01:TXN-{annee}-000003",
            f"SRC-POS-01:TXN-{annee}-000004",
        ],
        "checksum": rapport_import.checksum_sha256,
        "pipeline_nom": pipeline.name,
        "source_nom": source.name,
        "cle_client": cle_client,
        "cle_produit": cle_produit,
    }


def _nettoyer(session: Session, contexte: dict[str, Any]) -> None:
    session.rollback()
    session.execute(delete(Sale).where(Sale.business_key.in_(list(contexte["cles"]))))
    session.execute(delete(ImportFile).where(ImportFile.checksum_sha256 == contexte["checksum"]))
    session.execute(delete(PipelineRun).where(PipelineRun.id == contexte["run_id"]))
    session.execute(delete(Pipeline).where(Pipeline.name == contexte["pipeline_nom"]))
    session.execute(delete(DataSource).where(DataSource.name == contexte["source_nom"]))
    session.execute(delete(Customer).where(Customer.customer_key == contexte["cle_client"]))
    session.execute(delete(Product).where(Product.product_key == contexte["cle_produit"]))
    session.commit()


def _corriger_ligne_invalide(session: Session, contexte: dict[str, Any]) -> None:
    stage = session.get(StagedRecord, contexte["stage_invalide_id"])
    assert stage is not None
    payload = dict(contexte["payload_invalide"])
    payload["quantity"] = 2
    payload["amount"] = "20.00"
    stage.payload = payload
    session.commit()


def test_reprise_lot_en_echec_sans_doublon(session_db: Session, tmp_path: Path) -> None:
    contexte = _contexte_reprise(session_db, tmp_path)
    run_id = int(contexte["run_id"])
    try:
        # Un premier essai sans correction échoue encore sur le même lot.
        rapport_echec = reprendre_lots(session_db, run_id)
        assert rapport_echec.rows_loaded == 2
        assert rapport_echec.rows_inserted == 2
        assert rapport_echec.batches_processed == 1
        assert rapport_echec.errors
        assert len(rapport_echec.failed_batches) == 1
        assert rapport_echec.failed_batches[0]["batch"] == 2
        session_db.expire_all()
        run_relu = session_db.get(PipelineRun, run_id)
        assert run_relu is not None
        assert run_relu.status == "failed"
        assert run_relu.load_report is not None
        assert len(run_relu.load_report["failed_batches"]) == 1
        assert (
            session_db.scalar(
                select(func.count(Sale.id)).where(Sale.business_key.in_(contexte["cles"]))
            )
            == 2
        )

        # On corrige la ligne invalide puis on reprend : seul le lot 2 est rejoué.
        _corriger_ligne_invalide(session_db, contexte)
        rapport = reprendre_lots(session_db, run_id)
        assert rapport.errors == []
        assert rapport.failed_batches == []
        assert rapport.batches_processed == 2
        assert rapport.rows_loaded == 4
        assert rapport.rows_inserted == 4
        assert rapport.rows_unchanged == 0
        session_db.expire_all()
        run_final = session_db.get(PipelineRun, run_id)
        assert run_final is not None
        assert run_final.status == "success"
        assert run_final.error_message is None
        assert run_final.load_report is not None
        assert run_final.load_report["rows_loaded"] == 4
        assert run_final.load_report["failed_batches"] == []
        assert run_final.load_report["batches_processed"] == 2

        ventes = session_db.scalars(
            select(Sale).where(Sale.business_key.in_(contexte["cles"]))
        ).all()
        assert len(ventes) == 4
        assert len({vente.business_key for vente in ventes}) == 4
        for vente in ventes:
            assert vente.staged_record_id is not None
        evenements = [entree["event"] for entree in run_final.run_logs]
        assert "resume_started" in evenements
        assert "resume_batch" in evenements
        assert "load_completed" in evenements

        # Plus aucun lot en échec : la reprise est refusée.
        with pytest.raises(ChargementError, match="Aucun lot en échec"):
            reprendre_lots(session_db, run_id)
    finally:
        _nettoyer(session_db, contexte)


def test_reprise_run_inconnu_refusee(session_db: Session) -> None:
    with pytest.raises(ChargementError, match="introuvable"):
        reprendre_lots(session_db, 999_999_999)


def test_api_resume_propage_le_correlation_id_et_refuse_sans_lot_vain(
    session_db: Session, tmp_path: Path
) -> None:
    contexte = _contexte_reprise(session_db, tmp_path)
    run_id = int(contexte["run_id"])
    application = create_app(charger_settings(environment="ci"))

    def _session_test() -> Iterator[Session]:
        yield session_db

    application.dependency_overrides[get_db] = _session_test
    username, mot_de_passe = creer_utilisateur_test(session_db, role="admin")
    try:
        with TestClient(application, headers=entetes_basiques(username, mot_de_passe)) as client:
            # Sans correction : 200 mais le run reste en échec, lot toujours en attente.
            echec = client.post(
                f"/api/v1/runs/{run_id}/resume",
                headers={"X-Correlation-ID": "req-resume-1"},
            )
            assert echec.status_code == 200
            corps_echec = echec.json()
            assert corps_echec["status"] == "failed"
            assert corps_echec["correlation_id"] == "req-resume-1"
            assert len(corps_echec["failed_batches"]) == 1
            assert corps_echec["volumes"]["loaded"] == 2

            _corriger_ligne_invalide(session_db, contexte)

            reponse = client.post(
                f"/api/v1/runs/{run_id}/resume",
                headers={"X-Correlation-ID": "req-resume-2"},
            )
            assert reponse.status_code == 200
            corps = reponse.json()
            assert corps["status"] == "success"
            assert corps["correlation_id"] == "req-resume-1"
            assert corps["failed_batches"] == []
            assert corps["volumes"] == {"read": 3, "valid": 4, "rejected": 0, "loaded": 4}
            logs = corps["logs"]
            evenements_reprise = [
                entree
                for entree in logs
                if entree["event"] in {"resume_started", "resume_batch", "load_completed"}
            ]
            assert any(entree["event"] == "resume_batch" for entree in evenements_reprise)
            assert all(entree["correlation_id"] == "req-resume-1" for entree in evenements_reprise)

            # Run terminé : aucun lot en échec à reprendre -> 409.
            conflit = client.post(f"/api/v1/runs/{run_id}/resume")
            assert conflit.status_code == 409
    finally:
        application.dependency_overrides.clear()
        supprimer_utilisateur_test(session_db, username)
        _nettoyer(session_db, contexte)
