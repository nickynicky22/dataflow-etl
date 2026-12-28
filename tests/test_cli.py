"""Tests de la CLI ``dataflow`` (validate, run, history)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.cli import main
from app.db.session import build_engine
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    Sale,
)
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


def test_validate_jeu_demo_sans_base(
    dossier_demo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["validate", str(dossier_demo / "sales_dirty.csv")])
    assert code == 0
    sortie = json.loads(capsys.readouterr().out)
    assert sortie["filename"] == "sales_dirty.csv"
    assert sortie["rows_read"] == 1000
    assert sortie["rows_valid"] == 890
    assert sortie["rows_rejected"] == 110
    assert sortie["rejection_rate"] == pytest.approx(0.11)
    assert sortie["by_rule"]["Q1"] == 27
    assert sortie["by_rule"]["Q2"] == 15
    assert sortie["by_rule"]["Q3"] == 12
    assert sortie["by_rule"]["Q4"] == 18
    assert sortie["by_rule"]["Q5"] == 6
    assert sortie["by_rule"]["Q6"] == 14
    assert sortie["by_rule"]["Q7"] == 18
    assert sortie["by_rule"]["Q8"] == 0
    assert sortie["warnings_count"] == 110
    assert sortie["warnings_by_rule"]["Q9"] == 70
    assert sortie["warnings_by_rule"]["Q10"] == 40


def test_validate_fichier_introuvable_renvoie_une_erreur(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["validate", str(tmp_path / "absent.csv")])
    assert code == 1
    capture = capsys.readouterr()
    assert capture.out == ""
    assert "introuvable" in capture.err.lower()


def test_validate_extension_refusee(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    fichier = tmp_path / "donnees.txt"
    fichier.write_text("a,b\n1,2\n", encoding="utf-8")
    code = main(["validate", str(fichier)])
    assert code == 1
    assert "extension" in capsys.readouterr().err.lower()


def test_run_fichier_introuvable(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["run", str(tmp_path / "absent.csv")])
    assert code == 1
    assert "introuvable" in capsys.readouterr().err.lower()


def test_run_option_full_et_alias_force_acceptes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for option in ("--full", "--force"):
        code = main(["run", str(tmp_path / "absent.csv"), option])
        assert code == 1
        capture = capsys.readouterr()
        assert "introuvable" in capture.err.lower()
        assert "unrecognized" not in capture.err.lower()


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT correlation_id, run_logs FROM pipeline_runs LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0005) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def test_run_puis_history_propagent_le_correlation_id(
    tmp_path: Path,
    session_db: Session,
    capsys: pytest.CaptureFixture[str],
) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)
    pipeline_nom = f"pipeline-cli-{marque}"
    source_nom = f"SRC-CLI-{marque}"
    cle_client = "CUS-0040"
    cle_produit = "PRD-12"
    cles_client = (cle_client,)
    cles_produit = (cle_produit,)
    session_db.execute(delete(Customer).where(Customer.customer_key.in_(cles_client)))
    session_db.execute(delete(Product).where(Product.product_key.in_(cles_produit)))
    session_db.commit()

    lignes = [
        f"TXN-{annee}-000001,SRC-POS-01,2026-03-04,2,12.50,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000002,SRC-POS-01,2026-03-05,1,20.00,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
    ]
    fichier = tmp_path / f"cli_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    business_keys = [f"SRC-POS-01:TXN-{annee}-000001", f"SRC-POS-01:TXN-{annee}-000002"]
    run_id: int | None = None
    checksum: str | None = None
    try:
        code = main(
            [
                "--log-level",
                "ERROR",
                "run",
                str(fichier),
                "--pipeline",
                pipeline_nom,
                "--source",
                source_nom,
                "--correlation-id",
                "cli-cid-test",
            ]
        )
        assert code == 0
        sortie: dict[str, Any] = json.loads(capsys.readouterr().out)
        run_id = int(sortie["run_id"])
        checksum = str(sortie["import"]["checksum_sha256"])
        assert sortie["status"] == "success"
        assert sortie["correlation_id"] == "cli-cid-test"
        assert sortie["transform"]["rows_valid"] == 2
        assert sortie["load"]["rows_loaded"] == 2
        assert sortie["load"]["rows_inserted"] == 2

        session_db.expire_all()
        run = session_db.get(PipelineRun, run_id)
        assert run is not None
        assert run.correlation_id == "cli-cid-test"
        assert run.status == "success"
        assert run.run_logs
        assert all(entree["correlation_id"] == "cli-cid-test" for entree in run.run_logs)
        evenements = {entree["event"] for entree in run.run_logs}
        assert {"run_created", "import", "transform", "load_batch", "load_completed"} <= evenements

        ventes = session_db.scalars(select(Sale).where(Sale.business_key.in_(business_keys))).all()
        assert len(ventes) == 2

        code_history = main(["--log-level", "ERROR", "history", "--json", "--limit", "500"])
        assert code_history == 0
        historique = json.loads(capsys.readouterr().out)
        entree_run = next(item for item in historique["runs"] if item["id"] == run_id)
        assert entree_run["pipeline"] == pipeline_nom
        assert entree_run["status"] == "success"
        assert entree_run["rows_read"] == 2
        assert entree_run["rows_valid"] == 2
        assert entree_run["rows_loaded"] == 2
        assert entree_run["correlation_id"] == "cli-cid-test"

        code_table = main(
            ["--log-level", "ERROR", "history", "--status", "success", "--limit", "500"]
        )
        assert code_table == 0
        table = capsys.readouterr().out
        assert pipeline_nom in table
    finally:
        session_db.rollback()
        session_db.execute(delete(Sale).where(Sale.business_key.in_(business_keys)))
        if checksum is not None:
            session_db.execute(delete(ImportFile).where(ImportFile.checksum_sha256 == checksum))
        if run_id is not None:
            session_db.execute(delete(PipelineRun).where(PipelineRun.id == run_id))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline_nom))
        session_db.execute(delete(DataSource).where(DataSource.name == source_nom))
        session_db.execute(delete(Customer).where(Customer.customer_key.in_(cles_client)))
        session_db.execute(delete(Product).where(Product.product_key.in_(cles_produit)))
        session_db.commit()
