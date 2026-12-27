"""Dépendances FastAPI partagées."""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.db.session import get_session_factory


def get_db() -> Iterator[Session]:
    """Fournit une session SQLAlchemy et la ferme en fin de requête."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
