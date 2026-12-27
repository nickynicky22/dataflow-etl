"""Fixtures et utilitaires communs aux tests."""

from __future__ import annotations

import base64
import logging
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.config import Settings
from app.logging_config import reinitialiser_correlation_id
from app.models import AppUser
from app.security import creer_utilisateur
from sqlalchemy import delete
from sqlalchemy.orm import Session

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_DEMO = RACINE / "data" / "demo"


def charger_settings(**valeurs: Any) -> Settings:
    """Construit une configuration isolée, sans lire le fichier .env local.

    Pydantic Settings accepte `_env_file` à l'exécution, mais ce paramètre
    n'apparaît pas dans la signature typée : l'ignore ciblé est volontaire.
    """
    return Settings(_env_file=None, **valeurs)  # type: ignore[call-arg]


def creer_utilisateur_test(
    session: Session,
    *,
    role: str = "admin",
    mot_de_passe: str = "motdepasse-test",
) -> tuple[str, str]:
    """Crée un compte de test unique et commite ; renvoie (nom, mot de passe)."""
    username = f"test-{uuid.uuid4().hex[:8]}"
    creer_utilisateur(session, username, mot_de_passe, role=role)
    return username, mot_de_passe


def entetes_basiques(username: str, mot_de_passe: str) -> dict[str, str]:
    """Construit l'en-tête HTTP Basic pour un compte de test."""
    jeton = base64.b64encode(f"{username}:{mot_de_passe}".encode()).decode("ascii")
    return {"Authorization": f"Basic {jeton}"}


def supprimer_utilisateur_test(session: Session, username: str | None) -> None:
    """Supprime un compte de test et commite."""
    if username is None:
        return
    session.rollback()
    session.execute(delete(AppUser).where(AppUser.username == username))
    session.commit()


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
