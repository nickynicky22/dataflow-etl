"""Référentiels métier partagés (devises, clients, produits, catégories)."""

from __future__ import annotations

DEVISES_CONNUES: frozenset[str] = frozenset({"EUR", "USD", "GBP", "XOF"})
CLIENTS_CONNUS: frozenset[str] = frozenset(f"CUS-{numero:04d}" for numero in range(1, 41))
PRODUITS_CONNUS: frozenset[str] = frozenset(f"PRD-{numero:02d}" for numero in range(1, 13))
CATEGORIES_PRODUIT: frozenset[str] = frozenset(
    {"Accessoires", "Vêtements", "Maison", "Papeterie", "Électronique"}
)
