"""Routes HTML des écrans du MVP (semaine 5), rendues côté serveur."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.runs.parcours import construire_parcours_brut, construire_parcours_vente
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


@router.get("/impact", response_class=HTMLResponse, summary="Vue d'impact")
def ecran_impact(
    db: DbSession,
    file_id: Annotated[int | None, Query(description="Fichier importé.")] = None,
    rule: Annotated[str | None, Query(description="Code de règle qualité.")] = None,
    contract: Annotated[str | None, Query(description="Entité du contrat.")] = None,
) -> HTMLResponse:
    """Impact d'un fichier, d'une règle ou d'un contrat (ou catalogue par défaut)."""
    contenu = pages.rendre_impact(db, file_id=file_id, rule=rule, contract=contract)
    if contenu is None:
        cible = f"fichier #{file_id}" if file_id is not None else (rule or contract or "")
        message = page(
            "Impact introuvable",
            f'<div class="panneau"><p>Aucune donnée pour {echapper(cible)}.</p>'
            '<div class="boutons" style="margin-top:1rem"><a class="btn btn--primaire" '
            'href="/ui/impact">Retour à la vue d\'impact</a></div></div>',
            actif="/ui/impact",
            surtitre="Impact",
        )
        return HTMLResponse(message, status_code=404)
    return HTMLResponse(contenu)


@router.get(
    "/sales/{business_key}/lineage",
    response_class=HTMLResponse,
    summary="Parcours visuel d'une vente",
)
def ecran_parcours_vente(business_key: str, db: DbSession) -> HTMLResponse:
    """Parcours complet d'une vente : fichier → brut → validation → vente → SCD2."""
    parcours = construire_parcours_vente(db, business_key)
    if parcours is None:
        return _page_introuvable("Vente introuvable", f"La vente « {business_key} » n'existe pas.")
    return HTMLResponse(pages.rendre_parcours(db, parcours))


@router.get(
    "/raw/{raw_id}/lineage",
    response_class=HTMLResponse,
    summary="Parcours visuel d'une ligne brute",
)
def ecran_parcours_brut(raw_id: int, db: DbSession) -> HTMLResponse:
    """Parcours d'une ligne brute, validée ou rejetée."""
    parcours = construire_parcours_brut(db, raw_id)
    if parcours is None:
        return _page_introuvable(
            "Ligne brute introuvable", f"La ligne brute #{raw_id} n'existe pas."
        )
    return HTMLResponse(pages.rendre_parcours(db, parcours))


def _page_introuvable(titre: str, texte: str) -> HTMLResponse:
    message = page(
        titre,
        f'<div class="panneau"><p>{echapper(texte)}</p>'
        '<div class="boutons" style="margin-top:1rem"><a class="btn btn--primaire" '
        'href="/ui/impact">Vue d\'impact</a><a class="btn btn--secondaire" '
        'href="/ui/runs">Historique des runs</a></div></div>',
        actif="/ui/impact",
        surtitre="Lignée",
    )
    return HTMLResponse(message, status_code=404)


@router.get("/runs/{run_id}", response_class=HTMLResponse, summary="Détail d'un run")
def ecran_detail_run(run_id: int, db: DbSession) -> HTMLResponse:
    """Écran de détail d'un run, ou page 404 lisible."""
    contenu = pages.rendre_detail_run(db, run_id)
    if contenu is None:
        message = page(
            "Run introuvable",
            f'<div class="panneau"><p>Le run #{echapper(run_id)} n\'existe pas.</p>'
            '<div class="boutons" style="margin-top:1rem"><a class="btn btn--primaire" '
            'href="/ui/runs">Retour à l\'historique</a></div></div>',
            actif="/ui/runs",
            surtitre="Détail du run",
        )
        return HTMLResponse(message, status_code=404)
    return HTMLResponse(contenu)
