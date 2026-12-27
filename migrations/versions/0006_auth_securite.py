"""Authentification et rôles (semaine 6).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-27

Ajoute la table ``app_users`` : comptes locaux, empreinte scrypt du mot de passe
et rôle (``reader`` ou ``admin``). Aucun secret n'est stocké en clair.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Crée la table app_users."""
    op.create_table(
        "app_users",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("username", sa.String(length=100), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), server_default="reader", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_users")),
        sa.UniqueConstraint("username", name="uq_app_users_username"),
        sa.CheckConstraint("role IN ('reader', 'admin')", name="ck_app_users_role"),
    )


def downgrade() -> None:
    """Supprime la table app_users."""
    op.drop_table("app_users")
