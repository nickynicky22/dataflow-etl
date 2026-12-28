"""Test de réversibilité de la migration 0005 : downgrade vers 0004 puis upgrade head."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.config import get_settings
from app.db.session import build_engine
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

pytestmark = pytest.mark.integration

RACINE = Path(__file__).resolve().parents[1]


def _config_alembic() -> Config:
    config = Config(str(RACINE / "alembic.ini"))
    config.set_main_option("script_location", str(RACINE / "migrations"))
    config.set_main_option("sqlalchemy.url", get_settings().database_url.replace("%", "%%"))
    return config


def _colonnes(url: str, table: str) -> set[str]:
    moteur = build_engine(url)
    try:
        return {colonne["name"] for colonne in inspect(moteur).get_columns(table)}
    finally:
        moteur.dispose()


def test_migration_0005_reversible_downgrade_puis_upgrade() -> None:
    url = get_settings().database_url
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT correlation_id, run_logs FROM pipeline_runs LIMIT 1"))
            connexion.execute(text("SELECT staged_record_id FROM sales LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0005) non disponible pour les tests d'intégration")
    moteur.dispose()

    config = _config_alembic()
    try:
        command.downgrade(config, "0004")
        colonnes_runs = _colonnes(url, "pipeline_runs")
        colonnes_sales = _colonnes(url, "sales")
        assert "correlation_id" not in colonnes_runs
        assert "run_logs" not in colonnes_runs
        assert "staged_record_id" not in colonnes_sales

        command.upgrade(config, "head")
        colonnes_runs = _colonnes(url, "pipeline_runs")
        colonnes_sales = _colonnes(url, "sales")
        assert {"correlation_id", "run_logs"} <= colonnes_runs
        assert "staged_record_id" in colonnes_sales
    finally:
        command.upgrade(config, "head")


def test_migration_0007_reversible_downgrade_puis_upgrade() -> None:
    url = get_settings().database_url
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT trigger_origin FROM pipeline_runs LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0007) non disponible pour les tests d'intégration")
    moteur.dispose()

    config = _config_alembic()
    try:
        command.downgrade(config, "0006")
        assert "trigger_origin" not in _colonnes(url, "pipeline_runs")

        command.upgrade(config, "head")
        assert "trigger_origin" in _colonnes(url, "pipeline_runs")
    finally:
        command.upgrade(config, "head")


def _contrainte_role(url: str) -> str:
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            definition = connexion.execute(
                text(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid = 'app_users'::regclass AND conname LIKE '%app_users_role'"
                )
            ).scalar()
        return str(definition or "")
    finally:
        moteur.dispose()


def test_migration_0008_reversible_downgrade_puis_upgrade() -> None:
    url = get_settings().database_url
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0008) non disponible pour les tests d'intégration")
    moteur.dispose()

    config = _config_alembic()
    try:
        assert "operator" in _contrainte_role(url)
        command.downgrade(config, "0007")
        definition = _contrainte_role(url)
        assert "operator" not in definition
        assert "admin" in definition

        command.upgrade(config, "head")
        assert "operator" in _contrainte_role(url)
    finally:
        command.upgrade(config, "head")


def test_migration_0009_reversible_downgrade_puis_upgrade() -> None:
    url = get_settings().database_url
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1 FROM sale_versions LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0009) non disponible pour les tests d'intégration")
    moteur.dispose()

    config = _config_alembic()
    try:
        command.downgrade(config, "0008")
        assert "sale_versions" not in _tables(url)

        command.upgrade(config, "head")
        assert "sale_versions" in _tables(url)
        colonnes = _colonnes(url, "sale_versions")
        assert {
            "sale_id",
            "business_key",
            "version",
            "row_checksum",
            "is_current",
            "valid_from",
            "valid_to",
            "run_id",
            "staged_record_id",
        } <= colonnes

        moteur = build_engine(url)
        try:
            with moteur.connect() as connexion:
                ventes = connexion.execute(text("SELECT count(*) FROM sales")).scalar()
                versions = connexion.execute(text("SELECT count(*) FROM sale_versions")).scalar()
                courantes = connexion.execute(
                    text("SELECT count(*) FROM sale_versions WHERE is_current")
                ).scalar()
            assert versions == ventes
            assert courantes == ventes
        finally:
            moteur.dispose()
    finally:
        command.upgrade(config, "head")


def _tables(url: str) -> set[str]:
    moteur = build_engine(url)
    try:
        return set(inspect(moteur).get_table_names())
    finally:
        moteur.dispose()


def test_migration_0006_reversible_downgrade_puis_upgrade() -> None:
    url = get_settings().database_url
    moteur = build_engine(url)
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0006) non disponible pour les tests d'intégration")
    moteur.dispose()

    config = _config_alembic()
    try:
        command.downgrade(config, "0005")
        assert "app_users" not in _tables(url)

        command.upgrade(config, "head")
        assert "app_users" in _tables(url)
        colonnes = _colonnes(url, "app_users")
        assert {"username", "password_hash", "role", "is_active", "created_at"} <= colonnes
    finally:
        command.upgrade(config, "head")
