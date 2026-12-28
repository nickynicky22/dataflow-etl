"""Tests du planificateur intégré, du verrou anti-concurrence et de l'origine."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.api.deps import get_db
from app.db.session import build_engine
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
from app.runs.execution import (
    RunDejaEnCoursError,
    RunExecutionError,
    executer_run_complet,
    verrou_run,
)
from app.scheduler import (
    ID_TACHE,
    ID_TACHE_RETENTION,
    arreter_planificateur,
    construire_planificateur,
    demarrer_planificateur,
    installer_tache,
    installer_tache_retention,
)
from app.scheduler import planificateur as module_planificateur
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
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


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def _champs_cron(planificateur: BackgroundScheduler) -> dict[str, str]:
    job = planificateur.get_job(ID_TACHE)
    assert job is not None
    assert isinstance(job.trigger, CronTrigger)
    return {champ.name: str(champ) for champ in job.trigger.fields}


def test_planification_par_defaut_et_configurable() -> None:
    par_defaut = charger_settings()
    assert par_defaut.scheduler_enabled is True
    assert (par_defaut.scheduler_hour, par_defaut.scheduler_minute) == (2, 0)
    assert par_defaut.scheduler_timezone == "UTC"
    assert par_defaut.scheduler_input_path.name == "sales_dirty.csv"

    planificateur = construire_planificateur(
        charger_settings(
            scheduler_hour=6,
            scheduler_minute=30,
            scheduler_timezone="Europe/Paris",
        )
    )
    champs = _champs_cron(planificateur)
    assert champs["hour"] == "6"
    assert champs["minute"] == "30"


def test_reinstallation_au_demarrage_sans_doublon() -> None:
    planificateur = BackgroundScheduler(timezone="UTC")
    settings = charger_settings()
    installer_tache(planificateur, settings)
    installer_tache(planificateur, settings)
    installer_tache_retention(planificateur, settings)
    installer_tache_retention(planificateur, settings)
    # Les ajouts avant démarrage sont fusionnés par identifiant au démarrage.
    planificateur.start(paused=True)
    try:
        jobs = planificateur.get_jobs()
    finally:
        planificateur.shutdown(wait=False)
    assert len(jobs) == 2
    assert {job.id for job in jobs} == {ID_TACHE, ID_TACHE_RETENTION}


def test_planificateur_desactivable() -> None:
    assert demarrer_planificateur(charger_settings(scheduler_enabled=False)) is None
    assert demarrer_planificateur(charger_settings(environment="ci")) is None
    arreter_planificateur(None)

    sans_retention = construire_planificateur(charger_settings(retention_enabled=False))
    assert [job.id for job in sans_retention.get_jobs()] == [ID_TACHE]


def test_run_planifie_reussi_declenche_l_export_stockmind(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: dict[str, object] = {}

    def faux_run(*_: object, **__: object) -> SimpleNamespace:
        return SimpleNamespace(status="success", run_id=42)

    def faux_export(session: Session, run_id: int, *, racine: Path) -> SimpleNamespace:
        appels.update(session=session, run_id=run_id, racine=racine)
        return SimpleNamespace(dossier=racine / "2026-12-28", total_lignes=8)

    monkeypatch.setattr(module_planificateur, "executer_run_complet", faux_run)
    monkeypatch.setattr(module_planificateur, "exporter_stockmind", faux_export)
    module_planificateur.executer_run_planifie()

    assert appels["run_id"] == 42
    assert appels["racine"] == charger_settings().stockmind_export_path


def test_run_planifie_en_echec_n_ecrit_pas_d_export(monkeypatch: pytest.MonkeyPatch) -> None:
    def faux_run(*_: object, **__: object) -> SimpleNamespace:
        raise RunExecutionError("fichier refusé", run_id=43)

    def faux_export(*_: object, **__: object) -> None:
        raise AssertionError("aucun export ne doit être écrit pour un run raté")

    monkeypatch.setattr(module_planificateur, "executer_run_complet", faux_run)
    monkeypatch.setattr(module_planificateur, "exporter_stockmind", faux_export)
    module_planificateur.executer_run_planifie()


def test_lifespan_installe_la_tache_au_demarrage_et_l_arrete() -> None:
    for _ in range(2):
        application = create_app(charger_settings(environment="local", scheduler_enabled=True))
        with TestClient(application):
            planificateur = application.state.planificateur
            assert isinstance(planificateur, BackgroundScheduler)
            assert planificateur.running
            assert len(planificateur.get_jobs()) == 2
            assert planificateur.get_job(ID_TACHE) is not None
            assert planificateur.get_job(ID_TACHE_RETENTION) is not None
        assert not planificateur.running


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT trigger_origin FROM pipeline_runs LIMIT 1"))
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0007) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


@pytest.mark.integration
def test_second_declenchement_refuse_proprement(session_db: Session, tmp_path: Path) -> None:
    marque = uuid.uuid4().hex[:8]
    autre = Session(session_db.get_bind(), expire_on_commit=False)
    try:
        with verrou_run(session_db):
            fichier = tmp_path / f"verrou_{marque}.csv"
            fichier.write_text(_entete_csv(), encoding="utf-8")
            with pytest.raises(RunDejaEnCoursError) as erreur:
                executer_run_complet(
                    autre,
                    fichier,
                    pipeline_nom=f"pipeline-verrou-{marque}",
                    source_nom=f"SRC-VERROU-{marque}",
                    origine="cli",
                )
            assert "déjà en cours" in str(erreur.value)
    finally:
        autre.close()
    assert (
        session_db.scalar(
            text("SELECT count(*) FROM pipelines WHERE name = :nom"),
            {"nom": f"pipeline-verrou-{marque}"},
        )
        == 0
    )


@pytest.mark.integration
def test_verrou_libere_apres_echec_du_run(session_db: Session, tmp_path: Path) -> None:
    marque = uuid.uuid4().hex[:8]
    fichier = tmp_path / f"invalide_{marque}.txt"
    fichier.write_text("contenu", encoding="utf-8")
    pipeline_nom = f"pipeline-echec-{marque}"
    source_nom = f"SRC-ECHEC-{marque}"
    run_id: int | None = None
    try:
        with pytest.raises(RunExecutionError) as erreur:
            executer_run_complet(
                session_db,
                fichier,
                pipeline_nom=pipeline_nom,
                source_nom=source_nom,
                origine="cli",
            )
        run_id = erreur.value.run_id
        assert run_id is not None

        autre = Session(session_db.get_bind(), expire_on_commit=False)
        try:
            with verrou_run(autre):
                passe = True
        finally:
            autre.close()
        assert passe is True

        session_db.expire_all()
        run = session_db.get(PipelineRun, run_id)
        assert run is not None
        assert run.status == "failed"
        assert run.trigger_origin == "cli"
        assert "Extension non autorisée" in (run.error_message or "")
    finally:
        session_db.rollback()
        if run_id is not None:
            session_db.execute(delete(PipelineRun).where(PipelineRun.id == run_id))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline_nom))
        session_db.execute(delete(DataSource).where(DataSource.name == source_nom))
        session_db.commit()


@pytest.mark.integration
def test_run_planifie_visible_dans_api_et_ui(session_db: Session, tmp_path: Path) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)
    cle_client = f"CUS-{marque}"
    cle_produit = f"PRD-{marque}"
    source_ligne = f"SRC-{marque}"
    pipeline_nom = f"pipeline-planifie-{marque}"
    source_nom = f"SRC-PLAN-{marque}"
    session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session_db.execute(delete(Product).where(Product.product_key == cle_produit))
    session_db.commit()

    fichier = tmp_path / f"planifie_{marque}.csv"
    fichier.write_text(
        _entete_csv() + f"TXN-{annee}-000001,{source_ligne},2026-03-04,2,12.50,EUR,"
        f"{cle_client},{cle_produit},Awa Diallo,Sénégal,Sac en coton bio,Accessoires\n",
        encoding="utf-8",
    )
    run_id: int | None = None
    checksum: str | None = None
    business_key = f"{source_ligne}:TXN-{annee}-000001"
    username: str | None = None
    try:
        resultat = executer_run_complet(
            session_db,
            fichier,
            pipeline_nom=pipeline_nom,
            source_nom=source_nom,
            origine="planifie",
            batch_size=10,
        )
        run_id = resultat.run_id
        checksum = resultat.rapport_import.checksum_sha256
        assert resultat.status == "success"
        assert resultat.origine == "planifie"
        assert resultat.to_dict()["origine"] == "planifie"

        session_db.expire_all()
        run = session_db.get(PipelineRun, run_id)
        assert run is not None
        assert run.trigger_origin == "planifie"
        assert run.run_logs
        assert any(entree.get("event") == "run_created" for entree in run.run_logs)

        application = create_app(charger_settings(environment="ci"))

        def _session_test() -> Iterator[Session]:
            yield session_db

        application.dependency_overrides[get_db] = _session_test
        username, mot_de_passe = creer_utilisateur_test(session_db, role="reader")
        with TestClient(application, headers=entetes_basiques(username, mot_de_passe)) as client:
            liste = client.get("/api/v1/runs", params={"limit": 500})
            assert liste.status_code == 200
            resume = next(item for item in liste.json() if item["id"] == run_id)
            assert resume["trigger_origin"] == "planifie"

            detail = client.get(f"/api/v1/runs/{run_id}")
            assert detail.status_code == 200
            assert detail.json()["trigger_origin"] == "planifie"

            ui_liste = client.get("/ui/runs")
            assert ui_liste.status_code == 200
            assert "Origine" in ui_liste.text
            assert "planifie" in ui_liste.text

            ui_detail = client.get(f"/ui/runs/{run_id}")
            assert ui_detail.status_code == 200
            assert "Origine" in ui_detail.text
            assert "planifie" in ui_detail.text
    finally:
        supprimer_utilisateur_test(session_db, username)
        session_db.rollback()
        session_db.execute(delete(Sale).where(Sale.business_key == business_key))
        if checksum is not None:
            session_db.execute(delete(ImportFile).where(ImportFile.checksum_sha256 == checksum))
        if run_id is not None:
            session_db.execute(delete(PipelineRun).where(PipelineRun.id == run_id))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline_nom))
        session_db.execute(
            delete(DataSource).where(DataSource.name.in_([source_nom, source_ligne]))
        )
        session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
        session_db.execute(delete(Product).where(Product.product_key == cle_produit))
        session_db.commit()
