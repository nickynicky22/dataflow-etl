"""Q3 — sale_date analysable et réelle (format réel JJ/MM/AAAA ou AAAA-MM-JJ)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine, parse_date


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    valeur = valeur_brute(ligne, "sale_date")
    if not nettoyer_chaine(valeur):
        return ResultatRegle(ok=True)
    if parse_date(valeur) is None:
        return ResultatRegle(ok=False, message=f"Date invalide ou irréelle : {valeur!r}")
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q3",
    libelle="sale_date analysable et réelle",
    severite="bloquante",
    champ="sale_date",
    verifier=verifier,
)
