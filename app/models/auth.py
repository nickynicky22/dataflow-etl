"""Modèle des comptes applicatifs (authentification et rôles)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AppUser(Base):
    """Compte local : identifiant, empreinte de mot de passe et rôle.

    Rôles : ``reader`` (lecture seule), ``operator`` (lecture, lancement et
    reprise d'un lot) et ``admin`` (tout, plus la gestion des comptes). Les mots
    de passe ne sont jamais stockés en clair.
    """

    __tablename__ = "app_users"
    __table_args__ = (
        CheckConstraint("role IN ('reader', 'operator', 'admin')", name="ck_app_users_role"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default="reader")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
