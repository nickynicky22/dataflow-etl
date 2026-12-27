"""Chargement idempotent et historisation SCD2 (semaine 3).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-27

Ajoute l'empreinte de ligne des ventes (idempotence clé + checksum), le numéro
de version des référentiels SCD2 clients et produits, et le rapport de
chargement du run.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Ajoute l'empreinte de ligne, les versions SCD2 et le rapport de chargement."""
    op.add_column(
        "sales",
        sa.Column("row_checksum", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "pipeline_runs",
        sa.Column(
            "load_report",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.add_column(
        "customers",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "products",
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
    )

    op.execute(
        """
        UPDATE customers AS c
        SET version = v.rn
        FROM (
            SELECT id, row_number() OVER (
                PARTITION BY customer_key ORDER BY valid_from, id
            ) AS rn
            FROM customers
        ) AS v
        WHERE c.id = v.id
        """
    )
    op.execute(
        """
        UPDATE products AS p
        SET version = v.rn
        FROM (
            SELECT id, row_number() OVER (
                PARTITION BY product_key ORDER BY valid_from, id
            ) AS rn
            FROM products
        ) AS v
        WHERE p.id = v.id
        """
    )

    op.create_unique_constraint(
        "uq_customers_key_version",
        "customers",
        ["customer_key", "version"],
    )
    op.create_unique_constraint(
        "uq_products_key_version",
        "products",
        ["product_key", "version"],
    )


def downgrade() -> None:
    """Supprime les colonnes et contraintes ajoutées par la migration 0004."""
    op.drop_constraint("uq_products_key_version", "products", type_="unique")
    op.drop_constraint("uq_customers_key_version", "customers", type_="unique")
    op.drop_column("products", "version")
    op.drop_column("customers", "version")
    op.drop_column("pipeline_runs", "load_report")
    op.drop_column("sales", "row_checksum")
