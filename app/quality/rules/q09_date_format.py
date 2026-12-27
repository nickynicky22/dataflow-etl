"""Q9 — format de date non ISO (avertissement, normalisé, ligne conservée)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import est_date_fr


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    del contexte
    valeur = valeur_brute(ligne, "sale_date")
    if est_date_fr(valeur):
        return ResultatRegle(
            ok=False,
            message=f"Format de date non ISO (JJ/MM/AAAA) normalisé : {valeur!r}",
        )
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q9",
    libelle="format de date non ISO",
    severite="avertissement",
    champ="sale_date",
    verifier=verifier,
)
