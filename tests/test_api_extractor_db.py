"""Tests d'intégration de l'extraction API vers PostgreSQL.

Ces tests demandent une base PostgreSQL migrée. Ils sont ignorés si la base
n'est pas joignable.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import httpx2 as httpx
import pytest
from app.db.session import build_engine
from app.extractors import (
    ApiConfig,
    ApiRetryExhausted,
    extract_api,
)
from app.models import DataSource, ImportFile, Pipeline, PipelineRun, RawRecord
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1 FROM import_files LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _config(**surcharges: Any) -> ApiConfig:
    valeurs: dict[str, Any] = {
        "base_url": "https://api.test",
        "endpoint": "/ventes",
        "headers": {"Authorization": "Bearer jeton-test"},
        "page_size": 2,
        "max_attempts": 2,
        "retry_base_delay": 0.0,
        "timeout_seconds": 1.0,
    }
    valeurs.update(surcharges)
    return ApiConfig(**valeurs)


def _handler_pages(reponses: dict[int, list[dict[str, Any]]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer jeton-test"
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"data": reponses.get(page, [])})

    return httpx.MockTransport(handler)


def _creer_run(session: Session, marque: str) -> tuple[PipelineRun, list[str]]:
    source = DataSource(name=f"SRC-API-{marque}", source_type="api")
    session.add(source)
    session.flush()
    pipeline = Pipeline(name=f"pipeline-api-{marque}", data_source_id=source.id)
    session.add(pipeline)
    session.flush()
    run = PipelineRun(pipeline_id=pipeline.id, status="pending")
    session.add(run)
    session.commit()
    return run, [source.name, pipeline.name]


def _nettoyer(
    session: Session,
    *,
    marque: str,
    run_ids: list[int],
    checksums: list[str],
) -> None:
    if checksums:
        fichiers = session.scalars(
            select(ImportFile).where(ImportFile.checksum_sha256.in_(checksums))
        ).all()
        for fichier in fichiers:
            session.delete(fichier)
        session.commit()
    for run_id in run_ids:
        run = session.get(PipelineRun, run_id)
        if run is not None:
            session.delete(run)
    session.commit()
    for pipeline in session.scalars(
        select(Pipeline).where(Pipeline.name == f"pipeline-api-{marque}")
    ).all():
        session.delete(pipeline)
    for source in session.scalars(
        select(DataSource).where(DataSource.name == f"SRC-API-{marque}")
    ).all():
        session.delete(source)
    session.commit()


def test_extraction_api_paginee_puis_doublon(session_db: Session) -> None:
    marque = uuid.uuid4().hex[:8]
    run, _ = _creer_run(session_db, marque)
    reponses = {
        1: [{"transaction_id": f"A-{marque}"}, {"transaction_id": f"B-{marque}"}],
        2: [{"transaction_id": f"C-{marque}"}],
    }
    config = _config(endpoint=f"/ventes/{marque}")
    run_ids = [run.id]
    checksums: list[str] = []
    try:
        with httpx.Client(transport=_handler_pages(reponses)) as client:
            rapport = extract_api(
                config, session_db, run_id=run.id, client=client, sleep_func=lambda _: None
            )
        checksums.extend(rapport.page_checksums)
        assert rapport.status == "success"
        assert rapport.pages_read == 2
        assert rapport.pages_new == 2
        assert rapport.pages_duplicate == 0
        assert rapport.rows_received == 3
        assert rapport.rows_inserted == 3
        assert rapport.attempts_total == 2
        assert rapport.stop_reason == "short_page"
        assert len(rapport.page_checksums) == 2

        fichiers = session_db.scalars(select(ImportFile).where(ImportFile.run_id == run.id)).all()
        assert len(fichiers) == 2
        assert all(fichier.extension == "json" for fichier in fichiers)
        assert all(fichier.encoding == "utf-8" for fichier in fichiers)
        nb_bruts = session_db.scalar(
            select(func.count(RawRecord.id)).where(
                RawRecord.file_id.in_([fichier.id for fichier in fichiers])
            )
        )
        assert nb_bruts == 3

        session_db.refresh(run)
        assert run.status == "success"
        assert run.rows_read == 3
        assert run.rows_inserted == 3
        assert run.finished_at is not None

        # Deuxième extraction des mêmes pages : aucun doublon inséré.
        run2, _ = _creer_run(session_db, f"{marque}b")
        run_ids.append(run2.id)
        with httpx.Client(transport=_handler_pages(reponses)) as client:
            rapport2 = extract_api(
                config, session_db, run_id=run2.id, client=client, sleep_func=lambda _: None
            )
        assert rapport2.pages_duplicate == 2
        assert rapport2.pages_new == 0
        assert rapport2.rows_received == 3
        assert rapport2.rows_inserted == 0
        fichiers2 = session_db.scalars(select(ImportFile).where(ImportFile.run_id == run2.id)).all()
        assert fichiers2 == []
        total_bruts = session_db.scalar(
            select(func.count(RawRecord.id)).where(
                RawRecord.file_id.in_([fichier.id for fichier in fichiers])
            )
        )
        assert total_bruts == 3
    finally:
        _nettoyer(session_db, marque=marque, run_ids=run_ids, checksums=checksums)
        # Le second run créé utilise le pipeline de la même marque.
        session_db.execute(
            text("DELETE FROM pipelines WHERE name = :nom"),
            {"nom": f"pipeline-api-{marque}b"},
        )
        session_db.execute(
            text("DELETE FROM data_sources WHERE name = :nom"),
            {"nom": f"SRC-API-{marque}b"},
        )
        session_db.commit()


def test_extraction_api_echec_met_a_jour_le_run(session_db: Session) -> None:
    marque = uuid.uuid4().hex[:8]
    run, _ = _creer_run(session_db, marque)
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        return httpx.Response(500)

    try:
        config = _config(max_attempts=2, endpoint=f"/echec/{marque}")
        with (
            httpx.Client(transport=httpx.MockTransport(handler)) as client,
            pytest.raises(ApiRetryExhausted),
        ):
            extract_api(config, session_db, run_id=run.id, client=client, sleep_func=lambda _: None)
        assert appels["n"] == 2
        session_db.expire_all()
        run_relu = session_db.get(PipelineRun, run.id)
        assert run_relu is not None
        assert run_relu.status == "failed"
        assert run_relu.error_message is not None
        assert "500" in run_relu.error_message
        assert run_relu.finished_at is not None
        nb_fichiers = session_db.scalar(
            select(func.count(ImportFile.id)).where(ImportFile.run_id == run.id)
        )
        assert nb_fichiers == 0
    finally:
        _nettoyer(session_db, marque=marque, run_ids=[run.id], checksums=[])
