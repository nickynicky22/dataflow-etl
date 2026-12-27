"""Origine du déclenchement d'un run (V2, semaine 1).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-27

Ajoute ``pipeline_runs.trigger_origin`` : ``manuel``, ``cli`` ou ``planifie``.
La colonne est réversible (downgrade vers 0006).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Ajoute la colonne et sa contrainte de domaine."""
    op.add_column(
        "pipeline_runs",
        sa.Column(
            "trigger_origin",
            sa.String(length=20),
            server_default="manuel",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_pipeline_runs_trigger_origin",
        "pipeline_runs",
        "trigger_origin IN ('manuel', 'cli', 'planifie')",
    )


def downgrade() -> None:
    """Retire la contrainte puis la colonne."""
    op.drop_constraint("ck_pipeline_runs_trigger_origin", "pipeline_runs", type_="check")
    op.drop_column("pipeline_runs", "trigger_origin")
