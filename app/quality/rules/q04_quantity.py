"""Q4 — quantity entier strictement positif."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine, parse_quantite


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    valeur = valeur_brute(ligne, "quantity")
    if not nettoyer_chaine(valeur):
        return ResultatRegle(ok=False, message="quantity est obligatoire")
    quantite = parse_quantite(valeur)
    if quantite is None:
        return ResultatRegle(ok=False, message=f"quantity n'est pas un entier : {valeur!r}")
    if quantite <= 0:
        return ResultatRegle(
            ok=False,
            message=f"quantity doit être strictement positive : {valeur!r}",
        )
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q4",
    libelle="quantity entier strictement positif",
    severite="bloquante",
    champ="quantity",
    verifier=verifier,
)
