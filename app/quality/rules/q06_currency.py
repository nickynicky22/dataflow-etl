"""Q6 — currency dans le référentiel des devises."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import normaliser_devise


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    valeur = valeur_brute(ligne, "currency")
    devise = normaliser_devise(valeur)
    if devise not in contexte.devises:
        return ResultatRegle(ok=False, message=f"Devise inconnue : {valeur!r}")
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q6",
    libelle="currency dans le référentiel",
    severite="bloquante",
    champ="currency",
    verifier=verifier,
)
