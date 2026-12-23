"""Modèles SQLAlchemy.

Phase 0 : uniquement les tables techniques nécessaires à la chaîne Alembic.
Le schéma métier (data_sources, pipelines, runs, sales, customers, products…)
arrive en semaine 1, voir docs/adr/0001-architecture.md.
"""

from app.models.system import AppMetadata

__all__ = ["AppMetadata"]
