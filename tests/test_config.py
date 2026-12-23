"""Tests du chargement de la configuration."""

from __future__ import annotations

import pytest
from app.config import get_settings
from pydantic import ValidationError

from conftest import charger_settings


def test_valeurs_par_defaut(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in (
        "DATAFLOW_ENVIRONMENT",
        "DATAFLOW_LOG_LEVEL",
        "DATAFLOW_MAX_DEMO_ROWS",
        "DATAFLOW_DATABASE_URL",
        "DATAFLOW_DEMO_DATA_DIR",
    ):
        monkeypatch.delenv(variable, raising=False)
    settings = charger_settings()
    assert settings.app_name == "DataFlow ETL"
    assert settings.environment == "local"
    assert settings.api_prefix == "/api/v1"
    assert settings.demo_data_dir.name == "demo"
    assert settings.database_url.startswith("postgresql+psycopg://")


def test_lecture_depuis_l_environnement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATAFLOW_ENVIRONMENT", "ci")
    monkeypatch.setenv("DATAFLOW_LOG_LEVEL", "debug")
    monkeypatch.setenv("DATAFLOW_MAX_DEMO_ROWS", "42")
    settings = charger_settings()
    assert settings.environment == "ci"
    assert settings.log_level == "DEBUG"
    assert settings.max_demo_rows == 42


def test_url_postgres_normalisee() -> None:
    settings = charger_settings(database_url="postgres://u:p@localhost:5432/db")
    assert settings.database_url == "postgresql+psycopg://u:p@localhost:5432/db"


def test_url_vide_refusee() -> None:
    with pytest.raises(ValidationError):
        charger_settings(database_url="   ")


def test_niveau_log_invalide_refuse() -> None:
    with pytest.raises(ValidationError):
        charger_settings(log_level="VERBOSE")


def test_chemin_demo_absolu() -> None:
    settings = charger_settings()
    assert settings.demo_data_path.is_absolute()
    assert settings.demo_data_path.name == "demo"


def test_cache_de_la_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    monkeypatch.setenv("DATAFLOW_ENVIRONMENT", "staging")
    assert get_settings().environment == "staging"
    monkeypatch.setenv("DATAFLOW_ENVIRONMENT", "production")
    assert get_settings().environment == "staging"  # valeur mise en cache
    get_settings.cache_clear()
    assert get_settings().environment == "production"
    get_settings.cache_clear()
