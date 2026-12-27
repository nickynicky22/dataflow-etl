"""Routeur racine de l'API versionnée."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import auth, health, runs

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(runs.router)
