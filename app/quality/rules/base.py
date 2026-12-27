"""Socle des règles qualité (code stable, libellé, sévérité, motif)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from app.referentiels import (
    CLIENTS_CONNUS,
    DEVISES_CONNUES,
    PRODUITS_CONNUS,
)

Severite = Literal["bloquante", "avertissement"]


@dataclass
class ContexteQualite:
    """Contexte partagé pendant l'évaluation d'un lot de lignes."""

    cles_vues: set[tuple[str, str]] = field(default_factory=set)
    devises: frozenset[str] = DEVISES_CONNUES
    clients: frozenset[str] = CLIENTS_CONNUS
    produits: frozenset[str] = PRODUITS_CONNUS


@dataclass(frozen=True)
class ResultatRegle:
    """Résultat d'une règle : ``ok=False`` signale une violation (bloquante ou alerte)."""

    ok: bool
    message: str = ""


Verificateur = Callable[[Mapping[str, Any], ContexteQualite], ResultatRegle]


@dataclass(frozen=True)
class Regle:
    """Règle qualité avec code stable Q1 à Q10."""

    code: str
    libelle: str
    severite: Severite
    champ: str
    verifier: Verificateur

    @property
    def bloquante(self) -> bool:
        return self.severite == "bloquante"


def valeur_brute(ligne: Mapping[str, Any], champ: str) -> Any:
    """Retourne la valeur brute d'un champ, ou None s'il est absent."""
    return ligne.get(champ)
