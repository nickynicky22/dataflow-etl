"""Point d'entrée FastAPI de DataFlow ETL."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app import __version__
from app.api.router import api_router
from app.api.routes import ui as ui_routes
from app.config import Settings, get_settings
from app.logging_config import (
    configurer_logs,
    reset_correlation_id,
    set_correlation_id,
)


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
    configurer_logs(config.log_level)
    logger_api = logging.getLogger("app.api")

    @application.middleware("http")
    async def correlation_middleware(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Lit ou génère un correlation_id, l'expose en en-tête et dans les logs."""
        entete = request.headers.get("X-Correlation-ID")
        correlation_id = entete.strip() if entete and entete.strip() else uuid.uuid4().hex
        token = set_correlation_id(correlation_id)
        try:
            logger_api.info(
                "Requête reçue",
                extra={
                    "event": "request",
                    "method": request.method,
                    "path": request.url.path,
                },
            )
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = correlation_id
            logger_api.info(
                "Réponse envoyée",
                extra={
                    "event": "response",
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                },
            )
            return response
        finally:
            reset_correlation_id(token)

    # Santé exposée à la racine et sous le préfixe versionné.
    application.include_router(api_router)
    application.include_router(api_router, prefix=config.api_prefix)
    # Écrans HTML du MVP (semaine 5).
    application.include_router(ui_routes.router)

    @application.get("/", tags=["système"], summary="Identité du service")
    def racine() -> dict[str, str]:
        """Renvoie le nom, la version et les liens utiles du service."""
        return {
            "name": config.app_name,
            "version": __version__,
            "docs": "/docs",
            "health": "/health",
            "api_health": f"{config.api_prefix}/health",
            "ui": "/ui",
        }

    return application


app = create_app()
