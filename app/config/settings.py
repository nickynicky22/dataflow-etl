"""Paramètres de l'application, lus depuis l'environnement et le fichier .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environnement = Literal["local", "ci", "staging", "production"]

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Configuration typée de DataFlow ETL.

    Chaque variable d'environnement porte le préfixe ``DATAFLOW_``.
    Aucun secret ne doit avoir de valeur par défaut en production.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="DATAFLOW_",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "DataFlow ETL"
    environment: Environnement = "local"
    debug: bool = False
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"

    database_url: str = Field(
        default="postgresql+psycopg://dataflow:dataflow@localhost:5433/dataflow",
        description="URL SQLAlchemy de la base PostgreSQL.",
    )
    sql_echo: bool = False

    demo_data_dir: Path = Field(
        default=Path("data/demo"),
        description="Dossier du jeu de démonstration, relatif à la racine si non absolu.",
    )
    max_demo_rows: int = Field(default=10_000, ge=1)

    # Extraction API REST (F03). Le jeton reste un SecretStr et n'a pas de valeur par défaut.
    api_base_url: str | None = None
    api_token: SecretStr | None = None
    api_auth_header: str = "Authorization"
    api_auth_scheme: str = "Bearer"
    api_timeout_seconds: float = Field(default=10.0, gt=0)
    api_max_pages: int = Field(default=100, ge=1)
    api_max_attempts: int = Field(default=4, ge=1)
    api_retry_base_delay: float = Field(default=0.5, ge=0)

    # Limitation de débit en mémoire (semaine 6).
    rate_limit_enabled: bool = True
    rate_limit_requests: int = Field(default=120, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    # Planificateur intégré (V2, semaine 1) : un run complet par jour.
    scheduler_enabled: bool = True
    scheduler_hour: int = Field(default=2, ge=0, le=23)
    scheduler_minute: int = Field(default=0, ge=0, le=59)
    scheduler_timezone: str = "UTC"
    scheduler_input_file: Path = Field(default=Path("data/demo/sales_dirty.csv"))
    scheduler_pipeline: str = "pipeline-planifie"
    scheduler_source: str = "source-planifiee"
    scheduler_batch_size: int = Field(default=5000, ge=1)

    # Rétention automatisée (V2, semaine 2) : durées en jours, 0 = immédiat.
    retention_enabled: bool = True
    retention_hour: int = Field(default=3, ge=0, le=23)
    retention_minute: int = Field(default=0, ge=0, le=59)
    retention_import_files_days: int = Field(default=90, ge=0)
    retention_raw_records_days: int = Field(default=30, ge=0)
    retention_runs_days: int = Field(default=180, ge=0)

    # Export StockMind-AI (V2, semaine 4) : dossier daté à la fin d'un run planifié.
    stockmind_export_enabled: bool = True
    stockmind_export_dir: Path = Field(default=Path("exports/stockmind"))

    @field_validator("database_url")
    @classmethod
    def normaliser_url_base(cls, valeur: str) -> str:
        """Force le pilote psycopg 3 et refuse une URL vide."""
        url = valeur.strip()
        if not url:
            raise ValueError("DATAFLOW_DATABASE_URL ne peut pas être vide")
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @field_validator("log_level")
    @classmethod
    def normaliser_niveau_log(cls, valeur: str) -> str:
        niveau = valeur.strip().upper()
        autorises = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if niveau not in autorises:
            raise ValueError(f"Niveau de log inconnu : {valeur!r}")
        return niveau

    @property
    def demo_data_path(self) -> Path:
        """Chemin absolu du dossier de démonstration."""
        chemin = self.demo_data_dir
        return chemin if chemin.is_absolute() else PROJECT_ROOT / chemin

    @property
    def scheduler_input_path(self) -> Path:
        """Chemin absolu du fichier exécuté par la tâche planifiée."""
        chemin = self.scheduler_input_file
        return chemin if chemin.is_absolute() else PROJECT_ROOT / chemin

    @property
    def stockmind_export_path(self) -> Path:
        """Chemin absolu du dossier racine des exports StockMind-AI."""
        chemin = self.stockmind_export_dir
        return chemin if chemin.is_absolute() else PROJECT_ROOT / chemin


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Renvoie la configuration (mise en cache pour la durée du processus)."""
    return Settings()
