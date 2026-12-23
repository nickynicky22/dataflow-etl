"""Modèles techniques (métadonnées internes)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AppMetadata(Base):
    """Table clé/valeur de métadonnées.

    Elle sert de première migration minimale : elle prouve que la chaîne
    Alembic fonctionne sur PostgreSQL. Elle ne fait pas partie du schéma
    métier et sera étendue en semaine 1.
    """

    __tablename__ = "app_metadata"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
