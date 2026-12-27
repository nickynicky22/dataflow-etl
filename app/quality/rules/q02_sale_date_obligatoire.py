"""Q2 — sale_date renseignée."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    if not nettoyer_chaine(valeur_brute(ligne, "sale_date")):
        return ResultatRegle(ok=False, message="sale_date est obligatoire")
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q2",
    libelle="sale_date renseignée",
    severite="bloquante",
    champ="sale_date",
    verifier=verifier,
)
