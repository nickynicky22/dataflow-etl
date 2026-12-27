"""Q8 — product_key présent dans le référentiel produits."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    valeur = valeur_brute(ligne, "product_key")
    cle = nettoyer_chaine(valeur)
    if cle not in contexte.produits:
        return ResultatRegle(ok=False, message=f"Produit inconnu : {valeur!r}")
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q8",
    libelle="product_key présent dans le référentiel",
    severite="bloquante",
    champ="product_key",
    verifier=verifier,
)
