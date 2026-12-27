"""Endpoints de suivi des runs, export CSV des erreurs, reprise et lignée."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.extractors import FileImportError
from app.loaders import ChargementError, reprendre_lots
from app.models import Pipeline, PipelineRun
from app.runs import (
    exporter_erreurs_csv,
    lignee_vente,
    logs_synthetiques,
    volumes_run,
)
from app.runs.execution import RunDejaEnCoursError, RunExecutionError, executer_run_complet
from app.runs.rapport import generer_rapport_html
from app.runs.rapport_pdf import generer_rapport_pdf
from app.security.auth import (
    Utilisateur,
    exiger_admin,
    exiger_exploitation,
    exiger_lecture,
)

# Tout le routeur exige un compte actif (lecture ou administration) ;
# la reprise de lot exige en plus le rôle administration.
router = APIRouter(tags=["runs"], dependencies=[Depends(exiger_lecture)])

StatutRun = Literal["pending", "running", "success", "partial", "failed"]
DbSession = Annotated[Session, Depends(get_db)]
UtilisateurAdmin = Annotated[Utilisateur, Depends(exiger_admin)]
UtilisateurExploitation = Annotated[Utilisateur, Depends(exiger_exploitation)]


class RunVolumes(BaseModel):
    """Volumes consolidés du run."""

    read: int = Field(description="Lignes lues à l'extraction.")
    valid: int = Field(description="Lignes valides stagées.")
    rejected: int = Field(description="Lignes rejetées.")
    loaded: int = Field(description="Lignes chargées dans les tables métier.")


class RunSummary(BaseModel):
    """Résumé d'un run pour la liste et le détail."""

    id: int
    pipeline_id: int
    pipeline_name: str | None = None
    status: str
    trigger_origin: str = Field(description="Origine : manuel, cli ou planifie.")
    started_at: datetime | None = None
    finished_at: datetime | None = None
    correlation_id: str | None = None
    error_message: str | None = None
    volumes: RunVolumes


class RunDetail(RunSummary):
    """Détail complet d'un run."""

    force_reprocess: bool
    quality_report: dict[str, Any] | None = None
    load_report: dict[str, Any] | None = None
    failed_batches: list[dict[str, Any]] = Field(default_factory=list)
    logs: list[dict[str, Any]] = Field(default_factory=list)


class RunLogsResponse(BaseModel):
    """Logs synthétiques d'un run."""

    run_id: int
    logs: list[dict[str, Any]]


def _resume_run(session: Session, run: PipelineRun, pipeline_name: str | None) -> RunSummary:
    volumes = volumes_run(session, run)
    return RunSummary(
        id=run.id,
        pipeline_id=run.pipeline_id,
        pipeline_name=pipeline_name,
        status=run.status,
        trigger_origin=run.trigger_origin,
        started_at=run.started_at,
        finished_at=run.finished_at,
        correlation_id=run.correlation_id,
        error_message=run.error_message,
        volumes=RunVolumes(
            read=volumes.read,
            valid=volumes.valid,
            rejected=volumes.rejected,
            loaded=volumes.loaded,
        ),
    )


def _detail_run(session: Session, run: PipelineRun, pipeline_name: str | None) -> RunDetail:
    charge = run.load_report if isinstance(run.load_report, dict) else None
    lots_en_echec = [dict(lot) for lot in charge.get("failed_batches", [])] if charge else []
    resume = _resume_run(session, run, pipeline_name)
    return RunDetail(
        id=resume.id,
        pipeline_id=resume.pipeline_id,
        pipeline_name=resume.pipeline_name,
        status=resume.status,
        trigger_origin=resume.trigger_origin,
        started_at=resume.started_at,
        finished_at=resume.finished_at,
        correlation_id=resume.correlation_id,
        error_message=resume.error_message,
        volumes=resume.volumes,
        force_reprocess=run.force_reprocess,
        quality_report=run.quality_report if isinstance(run.quality_report, dict) else None,
        load_report=charge,
        failed_batches=lots_en_echec,
        logs=logs_synthetiques(run),
    )


def _nom_pipeline(session: Session, pipeline_id: int) -> str | None:
    pipeline = session.get(Pipeline, pipeline_id)
    return pipeline.name if pipeline is not None else None


@router.get("/runs", response_model=list[RunSummary], summary="Lister les runs")
def lister_runs(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    status: Annotated[StatutRun | None, Query()] = None,
) -> list[RunSummary]:
    """Liste les runs du plus récent au plus ancien, avec statut et volumes."""
    requete = (
        select(PipelineRun, Pipeline.name)
        .join(Pipeline, PipelineRun.pipeline_id == Pipeline.id)
        .order_by(PipelineRun.id.desc())
        .limit(limit)
    )
    if status is not None:
        requete = requete.where(PipelineRun.status == status)
    lignes = db.execute(requete).all()
    resultat: list[RunSummary] = []
    for run, nom_pipeline in lignes:
        resultat.append(_resume_run(db, run, nom_pipeline))
    return resultat


@router.get("/runs/{run_id}", response_model=RunDetail, summary="Détail d'un run")
def detail_run(run_id: int, db: DbSession) -> RunDetail:
    """Renvoie statut, volumes, rapports, lots en échec et logs synthétiques."""
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    return _detail_run(db, run, _nom_pipeline(db, run.pipeline_id))


@router.get(
    "/runs/{run_id}/logs",
    response_model=RunLogsResponse,
    summary="Logs synthétiques d'un run",
)
def logs_run(run_id: int, db: DbSession) -> RunLogsResponse:
    """Renvoie les logs synthétiques horodatés du run."""
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    return RunLogsResponse(run_id=run.id, logs=logs_synthetiques(run))


@router.get("/runs/{run_id}/errors.csv", summary="Exporter les erreurs du run en CSV")
def erreurs_run_csv(run_id: int, db: DbSession) -> Response:
    """Exporte les lignes rejetées du run au format CSV téléchargeable."""
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    contenu = exporter_erreurs_csv(db, run_id)
    return Response(
        content=contenu,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="errors_run_{run_id}.csv"',
        },
    )


@router.get(
    "/runs/{run_id}/report.pdf",
    summary="Exporter le rapport qualité du run en PDF",
)
def rapport_run_pdf(run_id: int, db: DbSession) -> Response:
    """Exporte un rapport PDF lisible par une personne non technique."""
    contenu = generer_rapport_pdf(db, run_id)
    if contenu is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    return Response(
        content=contenu,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="rapport_qualite_run_{run_id}.pdf"',
        },
    )


@router.get(
    "/runs/{run_id}/report.html",
    summary="Exporter le rapport qualité du run en HTML",
)
def rapport_run_html(run_id: int, db: DbSession) -> Response:
    """Exporte le rapport qualité du run (indicateurs et lignée simple) en HTML."""
    contenu = generer_rapport_html(db, run_id)
    if contenu is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    return Response(
        content=contenu,
        media_type="text/html; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="rapport_qualite_run_{run_id}.html"',
        },
    )


@router.post(
    "/runs",
    response_model=RunDetail,
    status_code=201,
    summary="Lancer un run complet (exploitation)",
)
def lancer_run(request: Request, db: DbSession, _exploitant: UtilisateurExploitation) -> RunDetail:
    """Lance le fichier planifié à la demande ; refusé si un run est déjà en cours."""
    settings = request.app.state.settings
    try:
        resultat = executer_run_complet(
            db,
            settings.scheduler_input_path,
            pipeline_nom=settings.scheduler_pipeline,
            source_nom=settings.scheduler_source,
            origine="manuel",
            batch_size=settings.scheduler_batch_size,
        )
    except RunDejaEnCoursError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (FileImportError, RunExecutionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    db.expire_all()
    run = db.get(PipelineRun, resultat.run_id)
    if run is None:  # pragma: no cover - le run vient d'être créé
        raise HTTPException(status_code=404, detail=f"Run introuvable : {resultat.run_id}")
    return _detail_run(db, run, _nom_pipeline(db, run.pipeline_id))


@router.post(
    "/runs/{run_id}/resume",
    response_model=RunDetail,
    summary="Reprendre les lots en échec d'un run",
)
def reprendre_run(run_id: int, db: DbSession, _exploitant: UtilisateurExploitation) -> RunDetail:
    """Rejoue uniquement les lots en échec, sans doublon."""
    run = db.get(PipelineRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    try:
        reprendre_lots(db, run_id)
    except ChargementError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.expire_all()
    run_relu = db.get(PipelineRun, run_id)
    if run_relu is None:  # pragma: no cover - le run vient d'être vérifié
        raise HTTPException(status_code=404, detail=f"Run introuvable : {run_id}")
    return _detail_run(db, run_relu, _nom_pipeline(db, run_relu.pipeline_id))


@router.get("/sales/{business_key}/lineage", summary="Lignée simple d'une vente")
def lignee_sale(business_key: str, db: DbSession) -> dict[str, Any]:
    """Remonte d'une vente à son enregistrement brut, son run et son fichier source."""
    lignee = lignee_vente(db, business_key)
    if lignee is None:
        raise HTTPException(status_code=404, detail=f"Vente introuvable : {business_key}")
    return lignee
