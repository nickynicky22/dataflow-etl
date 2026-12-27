"""Tests d'intégration de la transformation et des indicateurs qualité.

Ces tests demandent une base PostgreSQL migrée. Ils sont ignorés si la base
n'est pas joignable.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.db.session import build_engine
from app.extractors import import_file
from app.models import (
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    RawRecord,
    RejectedRecord,
    StagedRecord,
)
from app.transform.pipeline import transformer_run
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

RACINE = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1 FROM staged_records LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _annee_unique() -> str:
    return str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)


def _creer_run(session: Session, marque: str) -> PipelineRun:
    source = DataSource(name=f"SRC-QUAL-{marque}", source_type="file")
    session.add(source)
    session.flush()
    pipeline = Pipeline(name=f"pipeline-qual-{marque}", data_source_id=source.id)
    session.add(pipeline)
    session.flush()
    run = PipelineRun(pipeline_id=pipeline.id, status="pending")
    session.add(run)
    session.commit()
    return run


def _copier_avec_transactions_uniques(source: Path, destination: Path) -> Path:
    contenu = source.read_text(encoding="utf-8")
    contenu = contenu.replace("TXN-2026-", f"TXN-{_annee_unique()}-")
    destination.write_text(contenu, encoding="utf-8")
    return destination


def _nettoyer(session: Session, marque: str, checksums: list[str], run_id: int) -> None:
    if checksums:
        fichiers = session.scalars(
            select(ImportFile).where(ImportFile.checksum_sha256.in_(checksums))
        ).all()
        for fichier in fichiers:
            session.delete(fichier)
        session.commit()
    run = session.get(PipelineRun, run_id)
    if run is not None:
        session.delete(run)
    session.commit()
    for pipeline in session.scalars(
        select(Pipeline).where(Pipeline.name == f"pipeline-qual-{marque}")
    ).all():
        session.delete(pipeline)
    for source in session.scalars(
        select(DataSource).where(DataSource.name == f"SRC-QUAL-{marque}")
    ).all():
        session.delete(source)
    session.commit()


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def test_transformation_fichier_exemple_puis_idempotence(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    run = _creer_run(session_db, marque)
    fichier = _copier_avec_transactions_uniques(
        FIXTURES / "sample_sales.csv", tmp_path / f"ventes_{marque}.csv"
    )
    checksums: list[str] = []
    try:
        import_report = import_file(fichier, session_db, run_id=run.id)
        checksums.append(import_report.checksum_sha256)
        assert import_report.rows_inserted == 3

        rapport = transformer_run(session_db, run.id)
        assert rapport.rows_read == 3
        assert rapport.rows_valid == 3
        assert rapport.rows_rejected == 0
        assert rapport.rows_skipped == 0
        assert rapport.indicators is not None
        indicateurs = rapport.indicators
        assert indicateurs.rows_read == 3
        assert indicateurs.rows_valid == 3
        assert indicateurs.rows_rejected == 0
        assert indicateurs.rejection_rate == 0.0
        assert indicateurs.warnings_count == 2
        assert indicateurs.warnings_by_rule["Q9"]["count"] == 1
        assert indicateurs.warnings_by_rule["Q10"]["count"] == 1

        stagees = session_db.scalars(
            select(StagedRecord).where(StagedRecord.run_id == run.id)
        ).all()
        assert len(stagees) == 3
        par_transaction = {stage.payload["transaction_id"]: stage for stage in stagees}
        premiere = next(
            stage for identifiant, stage in par_transaction.items() if identifiant.endswith("1")
        )
        assert premiere.payload["amount"] == "25.00"
        assert premiere.payload["sale_date"] == "2026-03-04"
        assert premiere.payload["client"]["customer_key"] == "CUS-0001"
        assert premiere.payload["product"]["category"] == "Accessoires"
        assert premiere.quality_warnings == []

        seconde = next(
            stage for identifiant, stage in par_transaction.items() if identifiant.endswith("2")
        )
        assert seconde.payload["sale_date"] == "2026-04-05"
        assert seconde.payload["currency"] == "USD"
        assert {alerte["code"] for alerte in seconde.quality_warnings} == {"Q9", "Q10"}

        session_db.expire_all()
        run_relu = session_db.get(PipelineRun, run.id)
        assert run_relu is not None
        assert run_relu.quality_report is not None
        assert run_relu.quality_report["rows_valid"] == 3
        assert run_relu.quality_report["by_rule"]["Q1"]["count"] == 0
        assert run_relu.rows_rejected == 0

        # Rejouer la transformation du même run ne crée aucun doublon.
        rapport2 = transformer_run(session_db, run.id)
        assert rapport2.rows_valid == 0
        assert rapport2.rows_rejected == 0
        assert rapport2.rows_skipped == 3
        assert rapport2.indicators is not None
        assert rapport2.indicators.rows_valid == 3
        nb_stagees = session_db.scalar(
            select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run.id)
        )
        assert nb_stagees == 3
        nb_rejets = session_db.scalar(
            select(func.count(RejectedRecord.id)).where(RejectedRecord.run_id == run.id)
        )
        assert nb_rejets == 0
    finally:
        _nettoyer(session_db, marque, checksums, run.id)


def test_transformation_rejets_motives_et_plusieurs_regles(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    run = _creer_run(session_db, marque)
    annee = _annee_unique()
    lignes = [
        f"TXN-{annee}-000001,SRC-POS-01,2026-03-04,2,12.50,EUR,CUS-0001,PRD-01,"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000002,SRC-POS-01,2026-03-05,0,12.50,EUR,CUS-0001,PRD-01,"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000003,SRC-POS-01,2026-03-06,1,12.50,XYZ,CUS-0001,PRD-01,"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000001,SRC-POS-01,2026-03-07,1,12.50,EUR,CUS-0001,PRD-01,"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000005,SRC-POS-01,,1,-1.00,EUR,CUS-0001,PRD-99,"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
    ]
    fichier = tmp_path / f"rejets_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    checksums: list[str] = []
    try:
        rapport_import = import_file(fichier, session_db, run_id=run.id)
        checksums.append(rapport_import.checksum_sha256)
        assert rapport_import.rows_inserted == 5

        rapport = transformer_run(session_db, run.id)
        assert rapport.rows_read == 5
        assert rapport.rows_valid == 1
        assert rapport.rows_rejected == 4
        assert rapport.indicators is not None
        indicateurs = rapport.indicators
        assert indicateurs.rows_rejected == 4
        assert indicateurs.rejection_rate == pytest.approx(0.8)
        assert indicateurs.by_rule["Q1"].count == 1
        assert indicateurs.by_rule["Q2"].count == 1
        assert indicateurs.by_rule["Q4"].count == 1
        assert indicateurs.by_rule["Q5"].count == 1
        assert indicateurs.by_rule["Q6"].count == 1
        assert indicateurs.by_rule["Q8"].count == 1
        assert indicateurs.by_rule["Q3"].count == 0
        assert indicateurs.by_field["transaction_id"].count == 1
        assert indicateurs.by_field["quantity"].count == 1
        assert indicateurs.by_field["currency"].count == 1
        assert indicateurs.by_field["sale_date"].count == 1
        assert indicateurs.by_field["unit_price"].count == 1
        assert indicateurs.by_field["product_key"].count == 1
        assert indicateurs.by_rule["Q4"].rate == pytest.approx(0.2)

        rejets = session_db.scalars(
            select(RejectedRecord).where(RejectedRecord.run_id == run.id)
        ).all()
        assert len(rejets) == 6
        par_regle = {rejet.rule_code: rejet for rejet in rejets}
        assert par_regle["Q4"].field_name == "quantity"
        assert par_regle["Q4"].raw_value == "0"
        assert par_regle["Q4"].reason
        assert "positive" in par_regle["Q4"].reason
        assert par_regle["Q6"].field_name == "currency"
        assert par_regle["Q6"].raw_value == "XYZ"
        assert par_regle["Q1"].field_name == "transaction_id"
        assert par_regle["Q1"].raw_value == f"TXN-{annee}-000001"
        assert "doublon" in par_regle["Q1"].reason
        assert par_regle["Q2"].field_name == "sale_date"
        assert par_regle["Q2"].raw_value == ""
        assert par_regle["Q5"].field_name == "unit_price"
        assert par_regle["Q5"].raw_value == "-1.00"
        assert par_regle["Q8"].field_name == "product_key"
        assert par_regle["Q8"].raw_value == "PRD-99"
        for rejet in rejets:
            assert rejet.raw_record_id is not None
            assert rejet.row_number is not None
            assert rejet.payload

        nb_stagees = session_db.scalar(
            select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run.id)
        )
        assert nb_stagees == 1
        # Les lignes rejetées n'apparaissent jamais dans staged_records.
        stages = session_db.scalars(select(StagedRecord).where(StagedRecord.run_id == run.id)).all()
        assert stages[0].payload["transaction_id"] == f"TXN-{annee}-000001"
    finally:
        _nettoyer(session_db, marque, checksums, run.id)


def test_transformation_jeu_demo_declenche_plusieurs_regles(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    run = _creer_run(session_db, marque)
    fichier = _copier_avec_transactions_uniques(
        RACINE / "data" / "demo" / "sales_dirty.csv", tmp_path / f"demo_{marque}.csv"
    )
    checksums: list[str] = []
    try:
        rapport_import = import_file(fichier, session_db, run_id=run.id)
        checksums.append(rapport_import.checksum_sha256)
        assert rapport_import.rows_inserted == 1000

        rapport = transformer_run(session_db, run.id)
        assert rapport.rows_read == 1000
        assert rapport.rows_valid == 890
        assert rapport.rows_rejected == 110
        assert rapport.indicators is not None
        indicateurs = rapport.indicators
        assert indicateurs.rows_valid == 890
        assert indicateurs.rows_rejected == 110
        assert indicateurs.rejection_rate == pytest.approx(0.11)
        assert indicateurs.by_rule["Q1"].count == 27
        assert indicateurs.by_rule["Q2"].count == 15
        assert indicateurs.by_rule["Q3"].count == 12
        assert indicateurs.by_rule["Q4"].count == 18
        assert indicateurs.by_rule["Q5"].count == 6
        assert indicateurs.by_rule["Q6"].count == 14
        assert indicateurs.by_rule["Q7"].count == 18
        assert indicateurs.by_rule["Q8"].count == 0
        assert indicateurs.warnings_count == 110
        assert indicateurs.warnings_by_rule["Q9"]["count"] == 70
        assert indicateurs.warnings_by_rule["Q10"]["count"] == 40

        nb_stagees = session_db.scalar(
            select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run.id)
        )
        assert nb_stagees == 890
        nb_rejets = session_db.scalar(
            select(func.count(RejectedRecord.id)).where(
                RejectedRecord.run_id == run.id,
                RejectedRecord.raw_record_id.is_not(None),
            )
        )
        assert nb_rejets == 110
        nb_bruts = session_db.scalar(select(func.count(RawRecord.id)))
        assert nb_bruts is not None

        # Idempotence sur le jeu complet.
        rapport2 = transformer_run(session_db, run.id)
        assert rapport2.rows_skipped == 1000
        assert rapport2.rows_valid == 0
        assert rapport2.rows_rejected == 0
        assert (
            session_db.scalar(
                select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run.id)
            )
            == 890
        )
        assert (
            session_db.scalar(
                select(func.count(RejectedRecord.id)).where(
                    RejectedRecord.run_id == run.id,
                    RejectedRecord.raw_record_id.is_not(None),
                )
            )
            == 110
        )
    finally:
        _nettoyer(session_db, marque, checksums, run.id)
