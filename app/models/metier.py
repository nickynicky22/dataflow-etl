"""Modèles métier et de traçabilité (semaine 1).

Schéma complet : sources, pipelines, runs, fichiers importés, zone brute,
zone de staging, rejets, référentiels SCD2 et ventes consolidées.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, HorodatageMixin


class DataSource(HorodatageMixin, Base):
    """Source de données déclarée (fichier ou API)."""

    __tablename__ = "data_sources"
    __table_args__ = (
        CheckConstraint("source_type IN ('file', 'api')", name="ck_data_sources_source_type"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    source_type: Mapped[str] = mapped_column(String(30), nullable=False, server_default="file")
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class Pipeline(HorodatageMixin, Base):
    """Pipeline de traitement rattaché à une source."""

    __tablename__ = "pipelines"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    data_source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class PipelineRun(Base):
    """Exécution d'un pipeline (traçabilité et volumes)."""

    __tablename__ = "pipeline_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'success', 'partial', 'failed')",
            name="ck_pipeline_runs_status",
        ),
        Index("ix_pipeline_runs_pipeline_id", "pipeline_id"),
        Index("ix_pipeline_runs_correlation_id", "correlation_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pipeline_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("pipelines.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    trigger_origin: Mapped[str] = mapped_column(String(20), nullable=False, server_default="manuel")
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    run_logs: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    force_reprocess: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_inserted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    load_report: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ImportFile(Base):
    """Fichier importé, identifié par son empreinte SHA-256."""

    __tablename__ = "import_files"
    __table_args__ = (
        CheckConstraint(
            "status IN ('imported', 'duplicate', 'rejected', 'failed')",
            name="ck_import_files_status",
        ),
        CheckConstraint("size_bytes >= 0", name="ck_import_files_size"),
        Index("ix_import_files_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True
    )
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(10), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    encoding: Mapped[str | None] = mapped_column(String(30), nullable=True)
    delimiter: Mapped[str | None] = mapped_column(String(5), nullable=True)
    sheet_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="imported")
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_inserted: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    rows_rejected: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    columns_detected: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RawRecord(Base):
    """Ligne brute d'un fichier importé (zone brute)."""

    __tablename__ = "raw_records"
    __table_args__ = (
        UniqueConstraint("file_id", "row_number", name="uq_raw_records_file_row"),
        CheckConstraint("row_number >= 1", name="ck_raw_records_row_number"),
        Index("ix_raw_records_file_id", "file_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("import_files.id", ondelete="CASCADE"), nullable=False
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    row_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RejectedRecord(Base):
    """Ligne ou fichier rejeté, avec code règle, champ, valeur brute et motif."""

    __tablename__ = "rejected_records"
    __table_args__ = (
        Index("ix_rejected_records_file_id", "file_id"),
        Index("ix_rejected_records_run_id", "run_id"),
        Index("ix_rejected_records_rule_code", "rule_code"),
        Index("ix_rejected_records_raw_record_id", "raw_record_id"),
        UniqueConstraint("raw_record_id", "rule_code", name="uq_rejected_records_raw_rule"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("import_files.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True
    )
    raw_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("raw_records.id", ondelete="SET NULL"), nullable=True
    )
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rule_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    raw_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class StagedRecord(Base):
    """Ligne normalisée en zone de staging, avant chargement métier."""

    __tablename__ = "staged_records"
    __table_args__ = (
        UniqueConstraint("raw_record_id", name="uq_staged_records_raw_record"),
        Index("ix_staged_records_file_id", "file_id"),
        Index("ix_staged_records_run_id", "run_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    raw_record_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("raw_records.id", ondelete="CASCADE"), nullable=False
    )
    file_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("import_files.id", ondelete="CASCADE"), nullable=False
    )
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="sale")
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    quality_warnings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Customer(HorodatageMixin, Base):
    """Référentiel clients en SCD2."""

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="ck_customers_valid_period"
        ),
        UniqueConstraint("customer_key", "version", name="uq_customers_key_version"),
        Index("ix_customers_customer_key", "customer_key"),
        Index(
            "uq_customers_current_key",
            "customer_key",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    customer_key: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hashed_email: Mapped[str | None] = mapped_column(String(64), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Product(HorodatageMixin, Base):
    """Référentiel produits en SCD2."""

    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="ck_products_valid_period"
        ),
        UniqueConstraint("product_key", "version", name="uq_products_key_version"),
        Index("ix_products_product_key", "product_key"),
        Index(
            "uq_products_current_key",
            "product_key",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    product_key: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    default_unit_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Sale(Base):
    """Table métier des ventes consolidées."""

    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_sales_quantity"),
        CheckConstraint("unit_price >= 0", name="ck_sales_unit_price"),
        CheckConstraint("char_length(currency) = 3", name="ck_sales_currency"),
        Index("ix_sales_sale_date", "sale_date"),
        Index("ix_sales_customer_key", "customer_key"),
        Index("ix_sales_product_key", "product_key"),
        Index("ix_sales_run_id", "run_id"),
        Index("ix_sales_source_id", "source_id"),
        Index("ix_sales_staged_record_id", "staged_record_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    business_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    row_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_id: Mapped[str] = mapped_column(
        Text, ForeignKey("data_sources.name", ondelete="RESTRICT"), nullable=False
    )
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True
    )
    staged_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staged_records.id", ondelete="SET NULL"), nullable=True
    )
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    customer_key: Mapped[str] = mapped_column(String(20), nullable=False)
    product_key: Mapped[str] = mapped_column(String(20), nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SaleVersion(Base):
    """Historique SCD2 du contenu d'une vente (une version courante par vente).

    ``sales`` garde la version courante, lue par l'API et l'export. Chaque
    changement de contenu (checksum différent) ferme la version courante et en
    crée une nouvelle. Une ligne identique ne crée aucune version.
    """

    __tablename__ = "sale_versions"
    __table_args__ = (
        UniqueConstraint("sale_id", "version", name="uq_sale_versions_sale_version"),
        Index("ix_sale_versions_business_key", "business_key"),
        Index("ix_sale_versions_run_id", "run_id"),
        Index(
            "uq_sale_versions_current_sale",
            "sale_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="ck_sale_versions_valid_period"
        ),
        CheckConstraint("version >= 1", name="ck_sale_versions_version"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sale_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("sales.id", ondelete="CASCADE"), nullable=False
    )
    business_key: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    row_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sale_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    customer_key: Mapped[str] = mapped_column(String(20), nullable=False)
    product_key: Mapped[str] = mapped_column(String(20), nullable=False)
    run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pipeline_runs.id", ondelete="SET NULL"), nullable=True
    )
    staged_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staged_records.id", ondelete="SET NULL"), nullable=True
    )
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
