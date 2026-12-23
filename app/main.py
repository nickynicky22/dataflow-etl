"""Point d'entrée FastAPI de DataFlow ETL."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api.router import api_router
from app.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construit l'application FastAPI.

    La configuration est injectable pour les tests ; par défaut elle est lue
    depuis l'environnement (voir app/config/settings.py).
    """
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = config
        yield

    application = FastAPI(
        title=config.app_name,
        version=__version__,
        description=(
            "Collecte, transformation, contrôle qualité et chargement traçable "
            "des données vers PostgreSQL."
        ),
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    application.state.settings = config

    # Santé exposée à la racine et sous le préfixe versionné.
    application.include_router(api_router)
    application.include_router(api_router, prefix=config.api_prefix)

    @application.get("/", tags=["système"], summary="Identité du service")
    def racine() -> dict[str, str]:
        """Renvoie le nom, la version et les liens utiles du service."""
        return {
            "name": config.app_name,
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
            "api_health": f"{config.api_prefix}/health",
        }

    return application


app = create_app()
