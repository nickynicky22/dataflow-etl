"""Q5 — unit_price positif ou nul."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine, parse_decimal


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    valeur = valeur_brute(ligne, "unit_price")
    if not nettoyer_chaine(valeur):
        return ResultatRegle(ok=False, message="unit_price est obligatoire")
    prix = parse_decimal(valeur)
    if prix is None:
        return ResultatRegle(ok=False, message=f"unit_price invalide : {valeur!r}")
    if prix < 0:
        return ResultatRegle(
            ok=False,
            message=f"unit_price doit être positif ou nul : {valeur!r}",
        )
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q5",
    libelle="unit_price positif ou nul",
    severite="bloquante",
    champ="unit_price",
    verifier=verifier,
)
