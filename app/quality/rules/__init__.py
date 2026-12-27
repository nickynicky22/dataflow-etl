"""Catalogue des règles qualité Q1 à Q10 (un module par règle)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from app.quality.rules import (
    q01_transaction_id,
    q02_sale_date_obligatoire,
    q03_sale_date_valide,
    q04_quantity,
    q05_unit_price,
    q06_currency,
    q07_customer,
    q08_product,
    q09_date_format,
    q10_currency_format,
)
from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle

REGLES: tuple[Regle, ...] = (
    q01_transaction_id.REGLE,
    q02_sale_date_obligatoire.REGLE,
    q03_sale_date_valide.REGLE,
    q04_quantity.REGLE,
    q05_unit_price.REGLE,
    q06_currency.REGLE,
    q07_customer.REGLE,
    q08_product.REGLE,
    q09_date_format.REGLE,
    q10_currency_format.REGLE,
)
REGLES_PAR_CODE: dict[str, Regle] = {regle.code: regle for regle in REGLES}


def get_regle(code: str) -> Regle | None:
    """Retourne la règle associée à un code stable."""
    return REGLES_PAR_CODE.get(code)


def evaluer_ligne(
    ligne: Mapping[str, Any], contexte: ContexteQualite
) -> Iterator[tuple[Regle, ResultatRegle]]:
    """Évalue toutes les règles dans l'ordre Q1 à Q10."""
    for regle in REGLES:
        yield regle, regle.verifier(ligne, contexte)


__all__ = [
    "REGLES",
    "REGLES_PAR_CODE",
    "ContexteQualite",
    "Regle",
    "ResultatRegle",
    "evaluer_ligne",
    "get_regle",
]
