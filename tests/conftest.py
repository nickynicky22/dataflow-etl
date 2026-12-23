"""Fixtures et utilitaires communs aux tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from app.config import Settings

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
