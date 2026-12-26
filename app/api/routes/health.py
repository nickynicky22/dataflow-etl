"""Endpoint de santé avec contrôle de la base de données."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.config import Settings

router = APIRouter(tags=["système"])

StatutBase = Literal["ok", "unavailable"]


class HealthResponse(BaseModel):
    """Réponse de l'endpoint de santé."""

    status: Literal["ok"] = Field(default="ok", description="État du service.")
    app: str = Field(description="Nom de l'application.")
    version: str = Field(description="Version de l'application.")
    environment: str = Field(description="Environnement d'exécution.")
    database: StatutBase = Field(description="État de la connexion PostgreSQL.")


def verifier_base(database_url: str) -> StatutBase:
    """Exécute ``SELECT 1`` sur la base configurée et renvoie son état."""
    moteur: Engine | None = None
    try:
        moteur = create_engine(
            database_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError):
        return "unavailable"
    finally:
        if moteur is not None:
            moteur.dispose()
    return "ok"


def _reponse_sante(settings: Settings) -> HealthResponse:
    return HealthResponse(
        app=settings.app_name,
        version=__version__,
        environment=settings.environment,
        database=verifier_base(settings.database_url),
    )


@router.get("/health", response_model=HealthResponse, summary="État du service")
def health(request: Request) -> HealthResponse:
    """Renvoie l'état du service, sa version et l'état de la base."""
    settings: Settings = request.app.state.settings
    return _reponse_sante(settings)
