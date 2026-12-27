"""Q10 — devise non normalisée (casse, espaces) : avertissement, ligne conservée."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import normaliser_devise


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    valeur = valeur_brute(ligne, "currency")
    if valeur is None:
        return ResultatRegle(ok=True)
    texte = str(valeur)
    normalisee = normaliser_devise(valeur)
    if texte != normalisee:
        return ResultatRegle(
            ok=False,
            message=f"Devise non normalisée : {texte!r} -> {normalisee!r}",
        )
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q10",
    libelle="devise non normalisée (casse, espaces)",
    severite="avertissement",
    champ="currency",
    verifier=verifier,
)
