"""Transformation typée, rejets motivés et indicateurs qualité (semaine 2).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-26

Ajoute à ``rejected_records`` le champ fautif, la valeur brute, le run et la
ligne brute d'origine ; à ``staged_records`` le run, le type d'entité et les
avertissements qualité ; à ``pipeline_runs`` le rapport qualité du run.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Ajoute les colonnes de traçabilité qualité et de staging."""
    op.add_column(
        "rejected_records",
        sa.Column("field_name", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "rejected_records",
        sa.Column("raw_value", sa.Text(), nullable=True),
    )
    op.add_column(
        "rejected_records",
        sa.Column("run_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "rejected_records",
        sa.Column("raw_record_id", sa.BigInteger(), nullable=True),
    )
    op.create_foreign_key(
        "fk_rejected_records_run_id_pipeline_runs",
        "rejected_records",
        "pipeline_runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_rejected_records_raw_record_id_raw_records",
        "rejected_records",
        "raw_records",
        ["raw_record_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_rejected_records_run_id", "rejected_records", ["run_id"])
    op.create_index("ix_rejected_records_rule_code", "rejected_records", ["rule_code"])
    op.create_index("ix_rejected_records_raw_record_id", "rejected_records", ["raw_record_id"])
    op.create_unique_constraint(
        "uq_rejected_records_raw_rule",
        "rejected_records",
        ["raw_record_id", "rule_code"],
    )

    op.add_column(
        "staged_records",
        sa.Column("run_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "staged_records",
        sa.Column("entity_type", sa.String(length=20), server_default="sale", nullable=False),
    )
    op.add_column(
        "staged_records",
        sa.Column(
            "quality_warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_foreign_key(
        "fk_staged_records_run_id_pipeline_runs",
        "staged_records",
        "pipeline_runs",
        ["run_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_staged_records_run_id", "staged_records", ["run_id"])

    op.add_column(
        "pipeline_runs",
        sa.Column(
            "quality_report",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Supprime les colonnes ajoutées par la migration 0003."""
    op.drop_column("pipeline_runs", "quality_report")

    op.drop_index("ix_staged_records_run_id", table_name="staged_records")
    op.drop_constraint(
        "fk_staged_records_run_id_pipeline_runs", "staged_records", type_="foreignkey"
    )
    op.drop_column("staged_records", "quality_warnings")
    op.drop_column("staged_records", "entity_type")
    op.drop_column("staged_records", "run_id")

    op.drop_constraint("uq_rejected_records_raw_rule", "rejected_records", type_="unique")
    op.drop_index("ix_rejected_records_raw_record_id", table_name="rejected_records")
    op.drop_index("ix_rejected_records_rule_code", table_name="rejected_records")
    op.drop_index("ix_rejected_records_run_id", table_name="rejected_records")
    op.drop_constraint(
        "fk_rejected_records_raw_record_id_raw_records",
        "rejected_records",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_rejected_records_run_id_pipeline_runs",
        "rejected_records",
        type_="foreignkey",
    )
    op.drop_column("rejected_records", "raw_record_id")
    op.drop_column("rejected_records", "run_id")
    op.drop_column("rejected_records", "raw_value")
    op.drop_column("rejected_records", "field_name")
