"""Historique SCD2 des ventes (V2, semaine 4).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-28

Ajoute ``sale_versions`` : chaque vente conserve la version courante dans
``sales`` et une ligne d'historique par contenu (checksum) chargé. Le upgrade
reprend les ventes existantes comme version 1 courante. Le downgrade supprime
uniquement l'historique ; ``sales`` n'est pas modifiée.

Nommage : la convention SQLAlchemy ``ck_%(table_name)s_%(constraint_name)s``
ajoute le préfixe ``ck_sale_versions_`` aux noms de contraintes portés par le
modèle. Les noms explicites ci-dessous sont identiques après création.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Crée l'historique des ventes et reprend les ventes existantes."""
    op.create_table(
        "sale_versions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("sale_id", sa.BigInteger(), nullable=False),
        sa.Column("business_key", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("row_checksum", sa.String(length=64), nullable=True),
        sa.Column("sale_date", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency", sa.CHAR(length=3), nullable=False),
        sa.Column("customer_key", sa.String(length=20), nullable=False),
        sa.Column("product_key", sa.String(length=20), nullable=False),
        sa.Column("run_id", sa.BigInteger(), nullable=True),
        sa.Column("staged_record_id", sa.BigInteger(), nullable=True),
        sa.Column("is_current", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "valid_from",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_sale_versions_version"),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name="ck_sale_versions_valid_period",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["pipeline_runs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["staged_record_id"], ["staged_records.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sale_id", "version", name="uq_sale_versions_sale_version"),
    )
    op.create_index(
        "ix_sale_versions_business_key", "sale_versions", ["business_key"], unique=False
    )
    op.create_index("ix_sale_versions_run_id", "sale_versions", ["run_id"], unique=False)
    op.create_index(
        "uq_sale_versions_current_sale",
        "sale_versions",
        ["sale_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    # Reprise : chaque vente existante devient sa version 1 courante.
    op.execute(
        """
        INSERT INTO sale_versions (
            sale_id, business_key, version, row_checksum, sale_date, quantity,
            unit_price, amount, currency, customer_key, product_key, run_id,
            staged_record_id, is_current, valid_from, valid_to
        )
        SELECT
            id, business_key, 1, row_checksum, sale_date, quantity,
            unit_price, amount, currency, customer_key, product_key, run_id,
            staged_record_id, true, COALESCE(loaded_at, now()), NULL
        FROM sales
        """
    )


def downgrade() -> None:
    """Supprime l'historique des ventes, sans toucher à ``sales``."""
    op.drop_index(
        "uq_sale_versions_current_sale",
        table_name="sale_versions",
        postgresql_where=sa.text("is_current"),
    )
    op.drop_index("ix_sale_versions_run_id", table_name="sale_versions")
    op.drop_index("ix_sale_versions_business_key", table_name="sale_versions")
    op.drop_table("sale_versions")
