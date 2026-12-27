"""Fixtures et utilitaires communs aux tests."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.config import Settings
from app.logging_config import reinitialiser_correlation_id

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_DEMO = RACINE / "data" / "demo"


def charger_settings(**valeurs: Any) -> Settings:
    """Construit une configuration isolée, sans lire le fichier .env local.

    Pydantic Settings accepte `_env_file` à l'exécution, mais ce paramètre
    n'apparaît pas dans la signature typée : l'ignore ciblé est volontaire.
    """
    return Settings(_env_file=None, **valeurs)  # type: ignore[call-arg]


@pytest.fixture(scope="session")
def dossier_demo() -> Path:
    """Chemin du dossier du jeu de démonstration."""
    return DOSSIER_DEMO


@pytest.fixture(autouse=True)
def _nettoyer_logs_et_correlation() -> Iterator[None]:
    """Retire les handlers JSON et vide le corrélation id entre deux tests."""
    yield
    logger = logging.getLogger("app")
    for handler in list(logger.handlers):
        if getattr(handler, "_dataflow_json", False):
            logger.removeHandler(handler)
    reinitialiser_correlation_id()
