"""Première migration : table technique app_metadata.

Revision ID: 0001
Revises:
Create Date: 2026-12-22

Migration volontairement minimale (phase 0) : elle valide la chaîne Alembic
sur PostgreSQL. Le schéma métier complet arrive en semaine 1.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Crée la table app_metadata."""
    op.create_table(
        "app_metadata",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("value", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_app_metadata")),
    )


def downgrade() -> None:
    """Supprime la table app_metadata."""
    op.drop_table("app_metadata")
