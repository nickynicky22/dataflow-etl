"""Suivi des runs, logs synthétiques et lignée (semaine 4).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-27

Ajoute le corrélation id et les logs synthétiques au run, ainsi que le lien
de lignée optionnel d'une vente vers sa ligne stagée.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Ajoute corrélation id, logs synthétiques et lien de lignée."""
    op.add_column(
        "pipeline_runs",
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "pipeline_runs",
        sa.Column(
            "run_logs",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_index("ix_pipeline_runs_correlation_id", "pipeline_runs", ["correlation_id"])

    op.add_column(
        "sales",
        sa.Column("staged_record_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_sales_staged_record_id_staged_records",
        "sales",
        "staged_records",
        ["staged_record_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_sales_staged_record_id", "sales", ["staged_record_id"])


def downgrade() -> None:
    """Supprime les colonnes et index ajoutés par la migration 0005."""
    op.drop_index("ix_sales_staged_record_id", table_name="sales")
    op.drop_constraint("fk_sales_staged_record_id_staged_records", "sales", type_="foreignkey")
    op.drop_column("sales", "staged_record_id")

    op.drop_index("ix_pipeline_runs_correlation_id", table_name="pipeline_runs")
    op.drop_column("pipeline_runs", "run_logs")
    op.drop_column("pipeline_runs", "correlation_id")
