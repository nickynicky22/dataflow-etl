"""Tests d'intégration de l'API des runs, de l'export CSV et de la lignée.

Ces tests demandent une base PostgreSQL migrée (0005). Ils sont ignorés si la
base n'est pas joignable.
"""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from app.api.deps import get_db
from app.db.session import build_engine
from app.extractors import import_file
from app.loaders import charger_run
from app.main import create_app
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    Sale,
)
from app.transform.pipeline import transformer_run
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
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


@pytest.fixture
def client(session_db: Session) -> Iterator[TestClient]:
    application = create_app(charger_settings(environment="ci"))

    def _session_test() -> Iterator[Session]:
        yield session_db

    application.dependency_overrides[get_db] = _session_test
    username, mot_de_passe = creer_utilisateur_test(session_db, role="admin")
    try:
        with TestClient(
            application, headers=entetes_basiques(username, mot_de_passe)
        ) as client_test:
            yield client_test
    finally:
        application.dependency_overrides.clear()
        supprimer_utilisateur_test(session_db, username)


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def _annee_unique() -> str:
    return str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)


@pytest.fixture
def jeu_run(session_db: Session, tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Crée un run complet : 2 lignes valides, 1 rejetée Q4, chargement effectué."""
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cle_client = "CUS-0040"
    cle_produit = "PRD-12"
    session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session_db.execute(delete(Product).where(Product.product_key == cle_produit))
    session_db.commit()

    source = DataSource(name=f"SRC-API-RUN-{marque}", source_type="file")
    session_db.add(source)
    session_db.flush()
    pipeline = Pipeline(name=f"pipeline-api-run-{marque}", data_source_id=source.id)
    session_db.add(pipeline)
    session_db.flush()
    run = PipelineRun(pipeline_id=pipeline.id, status="pending")
    session_db.add(run)
    session_db.commit()

    lignes = [
        f"TXN-{annee}-000001,SRC-POS-01,2026-03-04,2,12.50,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000002,SRC-POS-01,2026-03-05,1,20.00,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000003,SRC-POS-01,2026-03-06,0,10.00,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
    ]
    fichier = tmp_path / f"api_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    rapport_import = import_file(fichier, session_db, run_id=run.id)
    transformer_run(session_db, run.id)
    charger_run(session_db, run.id)
    business_key = f"SRC-POS-01:TXN-{annee}-000001"
    donnees: dict[str, Any] = {
        "run_id": run.id,
        "fichier": fichier.name,
        "checksum": rapport_import.checksum_sha256,
        "business_key": business_key,
        "cles": [
            f"SRC-POS-01:TXN-{annee}-000001",
            f"SRC-POS-01:TXN-{annee}-000002",
        ],
        "pipeline_nom": pipeline.name,
        "source_nom": source.name,
        "cle_client": cle_client,
        "cle_produit": cle_produit,
    }
    try:
        yield donnees
    finally:
        session_db.rollback()
        session_db.execute(delete(Sale).where(Sale.business_key.in_(list(donnees["cles"]))))
        session_db.execute(
            delete(ImportFile).where(ImportFile.checksum_sha256 == donnees["checksum"])
        )
        session_db.execute(delete(PipelineRun).where(PipelineRun.id == run.id))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline.name))
        session_db.execute(delete(DataSource).where(DataSource.name == source.name))
        session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
        session_db.execute(delete(Product).where(Product.product_key == cle_produit))
        session_db.commit()


def test_liste_et_detail_du_run_avec_volumes_et_logs(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    run_id = jeu_run["run_id"]
    reponse = client.get("/api/v1/runs", params={"limit": 500})
    assert reponse.status_code == 200
    runs = reponse.json()
    resume = next(item for item in runs if item["id"] == run_id)
    assert resume["status"] == "success"
    assert resume["pipeline_name"] == jeu_run["pipeline_nom"]
    assert resume["volumes"] == {"read": 3, "valid": 2, "rejected": 1, "loaded": 2}

    detail = client.get(f"/api/v1/runs/{run_id}")
    assert detail.status_code == 200
    corps = detail.json()
    assert corps["volumes"] == {"read": 3, "valid": 2, "rejected": 1, "loaded": 2}
    assert corps["force_reprocess"] is False
    assert corps["quality_report"]["rows_rejected"] == 1
    assert corps["load_report"]["rows_loaded"] == 2
    assert corps["failed_batches"] == []
    evenements = [log["event"] for log in corps["logs"]]
    assert "import" in evenements
    assert "transform" in evenements
    assert "load_completed" in evenements

    logs = client.get(f"/api/v1/runs/{run_id}/logs")
    assert logs.status_code == 200
    assert logs.json()["run_id"] == run_id
    assert len(logs.json()["logs"]) == len(corps["logs"])

    filtre = client.get("/api/v1/runs", params={"status": "success", "limit": 500})
    assert filtre.status_code == 200
    assert any(item["id"] == run_id for item in filtre.json())


def test_export_csv_des_erreurs(client: TestClient, jeu_run: dict[str, object]) -> None:
    run_id = jeu_run["run_id"]
    reponse = client.get(f"/api/v1/runs/{run_id}/errors.csv")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/csv")
    assert "attachment" in reponse.headers["content-disposition"]
    assert f"errors_run_{run_id}.csv" in reponse.headers["content-disposition"]

    lignes = list(csv.DictReader(io.StringIO(reponse.text)))
    assert len(lignes) == 1
    ligne = lignes[0]
    assert ligne["rule_code"] == "Q4"
    assert ligne["field_name"] == "quantity"
    assert ligne["raw_value"] == "0"
    assert ligne["reason"]
    assert str(run_id) == ligne["run_id"]
    assert ligne["payload"]


def test_lignee_simple_vente_vers_brut_run_et_fichier(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    business_key = str(jeu_run["business_key"])
    reponse = client.get(f"/api/v1/sales/{quote(business_key, safe='')}/lineage")
    assert reponse.status_code == 200
    lignee = reponse.json()
    assert lignee["sale"]["business_key"] == business_key
    assert lignee["sale"]["run_id"] == jeu_run["run_id"]
    assert lignee["staged_record"]["id"]
    assert lignee["staged_record"]["raw_record_id"] == lignee["raw_record"]["id"]
    assert lignee["raw_record"]["row_number"] == lignee["staged_record"]["row_number"]
    assert lignee["raw_record"]["row_number"] >= 1
    assert lignee["raw_record"]["row_checksum"]
    assert lignee["run"]["id"] == jeu_run["run_id"]
    assert lignee["run"]["status"] == "success"
    assert lignee["source_file"]["filename"] == jeu_run["fichier"]
    assert lignee["source_file"]["checksum_sha256"] == jeu_run["checksum"]


def test_cas_d_erreur_404_et_422(client: TestClient) -> None:
    assert client.get("/api/v1/runs/999999999").status_code == 404
    assert client.get("/api/v1/runs/999999999/logs").status_code == 404
    assert client.get("/api/v1/runs/999999999/errors.csv").status_code == 404
    assert client.post("/api/v1/runs/999999999/resume").status_code == 404
    assert client.get("/api/v1/sales/INCONNU%3ATXN/lineage").status_code == 404
    assert client.get("/api/v1/runs", params={"status": "invalide"}).status_code == 422
    assert client.get("/api/v1/runs", params={"limit": 0}).status_code == 422
    assert client.get("/api/v1/runs", params={"limit": 10000}).status_code == 422
