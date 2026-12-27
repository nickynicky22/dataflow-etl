"""Q7 — customer_key présent dans le référentiel clients."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    valeur = valeur_brute(ligne, "customer_key")
    cle = nettoyer_chaine(valeur)
    if cle not in contexte.clients:
        return ResultatRegle(ok=False, message=f"Client inconnu : {valeur!r}")
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q7",
    libelle="customer_key présent dans le référentiel",
    severite="bloquante",
    champ="customer_key",
    verifier=verifier,
)
