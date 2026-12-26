"""Tests de l'endpoint de santé."""

from __future__ import annotations

from app import __version__
from app.api.routes.health import verifier_base
from app.main import create_app
from fastapi.testclient import TestClient

from conftest import charger_settings


def _client() -> TestClient:
    app = create_app(charger_settings(environment="ci", app_name="DataFlow ETL"))
    return TestClient(app)


def test_health_racine() -> None:
    with _client() as client:
        response = client.get("/health")
    assert response.status_code == 200
    corps = response.json()
    assert corps["status"] == "ok"
    assert corps["app"] == "DataFlow ETL"
    assert corps["version"] == __version__
    assert corps["environment"] == "ci"
    assert corps["database"] in {"ok", "unavailable"}


def test_health_sous_prefixe_versionne() -> None:
    with _client() as client:
        response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "database" in response.json()


def test_racine_donne_les_liens_utiles() -> None:
    with _client() as client:
        response = client.get("/")
    assert response.status_code == 200
    corps = response.json()
    assert corps["health"] == "/health"
    assert corps["api_health"] == "/api/v1/health"
    assert corps["docs"] == "/docs"


def test_openapi_contient_la_sante() -> None:
    with _client() as client:
        schema = client.get("/openapi.json").json()
    assert "/health" in schema["paths"]


def test_verifier_base_injoignable() -> None:
    statut = verifier_base("postgresql+psycopg://inconnu:inconnu@127.0.0.1:1/base")
    assert statut == "unavailable"
