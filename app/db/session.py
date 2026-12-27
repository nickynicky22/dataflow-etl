"""Création du moteur SQLAlchemy et des sessions."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def build_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    """Construit un moteur SQLAlchemy à partir de l'URL fournie ou de la config."""
    database_url = url or get_settings().database_url
    return create_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        future=True,
    )


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Moteur partagé du processus (créé à la première utilisation)."""
    settings = get_settings()
    return build_engine(settings.database_url, echo=settings.sql_echo)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Fabrique de sessions liée au moteur partagé."""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """Dépendance FastAPI : fournit une session et la ferme en fin de requête."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI partagée : session SQLAlchemy fermée en fin de requête."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
