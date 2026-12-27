"""Chargement des contrats de données versionnés (fichiers JSON par entité)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.config.settings import PROJECT_ROOT

TypeChamp = Literal["string", "integer", "decimal", "date"]

DOSSIER_CONTRATS = PROJECT_ROOT / "contracts"
MOTIF_VERSION = re.compile(r"^(?P<entite>[a-z][a-z0-9_]*)\.v(?P<version>\d+)\.json$")


class ContractError(ValueError):
    """Erreur de lecture ou de validation d'un contrat de données."""


class ChampContrat(BaseModel):
    """Définition d'un champ dans un contrat de données."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    type: TypeChamp
    required: bool = False
    description: str | None = None
    pattern: str | None = None
    format: Literal["email"] | None = None
    enum: list[str] | None = None
    max_length: int | None = Field(default=None, ge=1)
    minimum: int | float | None = None
    maximum: int | float | None = None
    max_digits: int | None = Field(default=None, ge=1)
    decimal_places: int | None = Field(default=None, ge=0)
    formats: list[Literal["iso", "fr"]] | None = None
    rules: list[str] = Field(default_factory=list)

    @field_validator("pattern")
    @classmethod
    def valider_motif(cls, valeur: str | None) -> str | None:
        if valeur is None:
            return None
        try:
            re.compile(valeur)
        except re.error as exc:  # pragma: no cover - contrat invalide
            raise ValueError(f"Expression régulière invalide : {valeur!r}") from exc
        return valeur


class Contrat(BaseModel):
    """Contrat de données versionné pour une entité."""

    model_config = ConfigDict(extra="forbid", strict=True)

    contract: str = Field(min_length=1)
    version: str = Field(min_length=1)
    entity: str = Field(min_length=1)
    description: str | None = None
    fields: list[ChampContrat] = Field(min_length=1)

    @field_validator("fields")
    @classmethod
    def champs_uniques(cls, champs: list[ChampContrat]) -> list[ChampContrat]:
        noms = [champ.name for champ in champs]
        if len(noms) != len(set(noms)):
            raise ValueError("Le contrat contient un champ en double")
        return champs

    @property
    def noms_champs(self) -> list[str]:
        return [champ.name for champ in self.fields]

    def champ(self, nom: str) -> ChampContrat | None:
        for candidat in self.fields:
            if candidat.name == nom:
                return candidat
        return None


def _lire_json(chemin: Path) -> dict[str, Any]:
    try:
        contenu = json.loads(chemin.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ContractError(f"Contrat illisible : {chemin} ({exc})") from exc
    except json.JSONDecodeError as exc:
        raise ContractError(f"Contrat JSON invalide : {chemin} ({exc})") from exc
    if not isinstance(contenu, dict):
        raise ContractError(f"Le contrat doit être un objet JSON : {chemin}")
    return contenu


def _valider(charge: dict[str, Any], chemin: Path) -> Contrat:
    try:
        return Contrat.model_validate(charge)
    except ValidationError as exc:
        raise ContractError(f"Contrat invalide : {chemin} ({exc})") from exc


def lister_contrats(dossier: Path = DOSSIER_CONTRATS) -> dict[str, list[tuple[int, Path]]]:
    """Liste les contrats disponibles par entité, versions triées croissantes."""
    resultat: dict[str, list[tuple[int, Path]]] = {}
    if not dossier.is_dir():
        return resultat
    for chemin in sorted(dossier.glob("*.json")):
        correspondance = MOTIF_VERSION.match(chemin.name)
        if correspondance is None:
            continue
        entite = correspondance.group("entite")
        version = int(correspondance.group("version"))
        resultat.setdefault(entite, []).append((version, chemin))
    for versions in resultat.values():
        versions.sort(key=lambda element: element[0])
    return resultat


def charger_contrat(source: str | Path, dossier: Path = DOSSIER_CONTRATS) -> Contrat:
    """Charge un contrat depuis un chemin ou un nom d'entité (dernière version)."""
    chemin = Path(source)
    if not chemin.exists() and not chemin.is_absolute():
        versions = lister_contrats(dossier).get(str(source), [])
        if not versions:
            raise ContractError(f"Contrat introuvable : {source}")
        chemin = versions[-1][1]
    if not chemin.is_file():
        raise ContractError(f"Contrat introuvable : {chemin}")
    return _valider(_lire_json(chemin), chemin)
