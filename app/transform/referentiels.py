"""Réexport des référentiels métier pour le package transform."""

from __future__ import annotations

from app.referentiels import (
    CATEGORIES_PRODUIT,
    CLIENTS_CONNUS,
    DEVISES_CONNUES,
    PRODUITS_CONNUS,
)

__all__ = [
    "CATEGORIES_PRODUIT",
    "CLIENTS_CONNUS",
    "DEVISES_CONNUES",
    "PRODUITS_CONNUS",
]
