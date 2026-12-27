"""Routes HTML des écrans du MVP (semaine 5), rendues côté serveur."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.security.auth import exiger_lecture
from app.ui import pages
from app.ui.layout import page
from app.ui.theme import echapper

router = APIRouter(
    prefix="/ui",
    tags=["interface"],
    dependencies=[Depends(exiger_lecture)],
)

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_class=HTMLResponse, summary="Vue d'ensemble")
def ecran_vue_ensemble(db: DbSession) -> HTMLResponse:
    """Écran d'accueil : compteurs et derniers runs."""
    return HTMLResponse(pages.rendre_vue_ensemble(db))


@router.get("/sources", response_class=HTMLResponse, summary="Sources")
def ecran_sources(db: DbSession) -> HTMLResponse:
    """Écran des sources déclarées."""
    return HTMLResponse(pages.rendre_sources(db))


@router.get("/pipeline", response_class=HTMLResponse, summary="Pipeline")
def ecran_pipeline(db: DbSession) -> HTMLResponse:
    """Écran du pipeline et des règles qualité."""
    return HTMLResponse(pages.rendre_pipeline(db))


@router.get("/runs", response_class=HTMLResponse, summary="Historique des runs")
def ecran_runs(
    db: DbSession,
    status: Annotated[str | None, Query(description="Filtre de statut.")] = None,
) -> HTMLResponse:
    """Écran de l'historique des runs."""
    return HTMLResponse(pages.rendre_runs(db, status))


@router.get("/runs/{run_id}", response_class=HTMLResponse, summary="Détail d'un run")
def ecran_detail_run(run_id: int, db: DbSession) -> HTMLResponse:
    """Écran de détail d'un run, ou page 404 lisible."""
    contenu = pages.rendre_detail_run(db, run_id)
    if contenu is None:
        message = page(
            "Run introuvable",
            f'<div class="panneau"><p>Le run #{echapper(run_id)} n\'existe pas.</p>'
            '<div class="boutons"><a class="bouton" href="/ui/runs">'
            "Retour à l'historique</a></div></div>",
            actif="/ui/runs",
        )
        return HTMLResponse(message, status_code=404)
    return HTMLResponse(contenu)
