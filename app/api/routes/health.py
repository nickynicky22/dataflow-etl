"""Endpoint de santé.

La vérification ne touche pas la base : elle indique seulement que le
processus répond. Un contrôle de dépendance viendra avec l'observabilité (V2).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app import __version__
from app.config import Settings

router = APIRouter(tags=["système"])


class HealthResponse(BaseModel):
    """Réponse de l'endpoint de santé."""

    status: Literal["ok"] = Field(default="ok", description="État du service.")
    app: str = Field(description="Nom de l'application.")
    version: str = Field(description="Version de l'application.")
    environment: str = Field(description="Environnement d'exécution.")


def _reponse_sante(settings: Settings) -> HealthResponse:
    return HealthResponse(
        app=settings.app_name,
        version=__version__,
        environment=settings.environment,
    )


@router.get("/health", response_model=HealthResponse, summary="État du service")
def health(request: Request) -> HealthResponse:
    """Renvoie l'état du service et sa version."""
    settings: Settings = request.app.state.settings
    return _reponse_sante(settings)
