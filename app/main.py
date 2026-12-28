"""Point d'entrée FastAPI de DataFlow ETL."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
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
from app.scheduler import arreter_planificateur, demarrer_planificateur
from app.security.rate_limit import LimiteurDebit

CSP_APPLICATION = (
    "default-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)
CSP_DOCUMENTATION = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "img-src 'self' data: https://fastapi.tiangolo.com; "
    "font-src 'self' https://cdn.jsdelivr.net; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)
CHEMINS_SANS_LIMITE = frozenset({"/health", "/api/v1/health"})


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construit l'application FastAPI.

    La configuration est injectable pour les tests ; par défaut elle est lue
    depuis l'environnement (voir app/config/settings.py).
    """
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = config
        # La tâche planifiée est réinstallée à chaque démarrage (id stable).
        planificateur = demarrer_planificateur(config)
        app.state.planificateur = planificateur
        try:
            yield
        finally:
            arreter_planificateur(planificateur)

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
    application.state.limiteur = LimiteurDebit(
        config.rate_limit_requests,
        config.rate_limit_window_seconds,
    )
    configurer_logs(config.log_level)
    logger_api = logging.getLogger("app.api")

    # Ordre d'empilement : la dernière ajoutée est la plus externe.
    # 1) Limitation de débit (retourne 429 sans appeler la route).
    @application.middleware("http")
    async def limitation_debit(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Applique la fenêtre glissante par adresse client."""
        if config.rate_limit_enabled and request.url.path.rstrip("/") not in CHEMINS_SANS_LIMITE:
            cle = request.client.host if request.client is not None else "inconnu"
            autorise, retry_after = application.state.limiteur.autoriser(cle)
            if not autorise:
                response_limite = JSONResponse(
                    status_code=429,
                    content={
                        "detail": (f"Trop de requêtes. Réessayez dans {retry_after} seconde(s).")
                    },
                    headers={"Retry-After": str(retry_after)},
                )
                response_limite.headers["X-RateLimit-Limit"] = str(config.rate_limit_requests)
                return response_limite
        return await call_next(request)

    # 2) En-têtes de sécurité sur toutes les réponses.
    @application.middleware("http")
    async def en_tetes_securite(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Ajoute les en-têtes de sécurité HTTP à chaque réponse."""
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        chemin = request.url.path
        if chemin.startswith("/docs") or chemin.startswith("/redoc"):
            csp = CSP_DOCUMENTATION
        else:
            csp = CSP_APPLICATION
        response.headers.setdefault("Content-Security-Policy", csp)
        if config.environment == "production":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    # 3) Corrélation JSON (la plus externe : même les 429 portent l'en-tête).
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
    # Ressources statiques de l'interface (CSS, JS, polices système) : aucun CDN.
    dossier_static = Path(__file__).resolve().parent / "ui" / "static"
    application.mount("/ui/static", StaticFiles(directory=str(dossier_static)), name="ui-static")
    # Écrans HTML du MVP (semaine 5), protégés par l'authentification (semaine 6).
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
