"""Q1 — transaction_id renseigné et unique par source."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.quality.rules.base import ContexteQualite, Regle, ResultatRegle, valeur_brute
from app.transform.normalisation import nettoyer_chaine


def verifier(ligne: Mapping[str, Any], contexte: ContexteQualite) -> ResultatRegle:
    transaction_id = nettoyer_chaine(valeur_brute(ligne, "transaction_id"))
    if not transaction_id:
        return ResultatRegle(ok=False, message="transaction_id est obligatoire")
    source_id = nettoyer_chaine(valeur_brute(ligne, "source_id"))
    cle = (source_id, transaction_id)
    if cle in contexte.cles_vues:
        return ResultatRegle(
            ok=False,
            message=(
                f"transaction_id en doublon pour la source {source_id!r} : {transaction_id!r}"
            ),
        )
    contexte.cles_vues.add(cle)
    return ResultatRegle(ok=True)


REGLE = Regle(
    code="Q1",
    libelle="transaction_id renseigné et unique",
    severite="bloquante",
    champ="transaction_id",
    verifier=verifier,
)
