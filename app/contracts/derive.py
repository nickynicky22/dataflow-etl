"""Détection de dérive entre un contrat de données et les données reçues.

Compare d'abord la structure (colonnes manquantes ou inattendues), puis les
valeurs (champs obligatoires vides, types, formats, domaines, longueurs et
bornes). Le rapport obtenu est lisible en JSON ou en texte.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.contracts.contrat import ChampContrat, Contrat
from app.extractors.file_reader import lire_fichier

MOTIF_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MOTIF_ENTIER = re.compile(r"^[+-]?\d+$")
MOTIF_DECIMAL = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
FORMAT_DATE_FR = "%d/%m/%Y"
MAX_EXEMPLES = 5


@dataclass(frozen=True)
class Ecart:
    """Écart constaté entre le contrat et les données reçues."""

    categorie: str
    champ: str
    nombre: int
    message: str
    gravite: str = "erreur"
    exemples: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "categorie": self.categorie,
            "champ": self.champ,
            "gravite": self.gravite,
            "nombre": self.nombre,
            "message": self.message,
            "exemples": list(self.exemples),
        }


@dataclass(frozen=True)
class RapportDerive:
    """Rapport de dérive d'un jeu de données par rapport à un contrat."""

    contrat: str
    version: str
    entite: str
    fichier: str | None
    colonnes_recues: list[str]
    lignes_analysees: int
    ecarts: list[Ecart] = field(default_factory=list)

    @property
    def en_derive(self) -> bool:
        return bool(self.ecarts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contrat": self.contrat,
            "version": self.version,
            "entite": self.entite,
            "fichier": self.fichier,
            "colonnes_recues": list(self.colonnes_recues),
            "lignes_analysees": self.lignes_analysees,
            "en_derive": self.en_derive,
            "nombre_ecarts": len(self.ecarts),
            "ecarts": [ecart.to_dict() for ecart in self.ecarts],
        }

    def to_text(self) -> str:
        """Rapport texte lisible, une ligne par écart."""
        entete = (
            f"Contrat {self.contrat} v{self.version} ({self.entite})"
            f" — fichier {self.fichier or '(mémoire)'}"
            f" — {self.lignes_analysees} ligne(s) analysée(s)"
        )
        if not self.ecarts:
            return f"{entete}\nAucune dérive détectée."
        lignes = [entete, f"Dérive détectée : {len(self.ecarts)} écart(s)."]
        for ecart in self.ecarts:
            exemples = f" — ex. : {', '.join(ecart.exemples)}" if ecart.exemples else ""
            lignes.append(
                f"- [{ecart.gravite}] {ecart.categorie} / {ecart.champ} "
                f"({ecart.nombre}) : {ecart.message}{exemples}"
            )
        return "\n".join(lignes)


def _texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        return valeur.isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    return str(valeur)


def _date_valide(valeur: str, formats: Sequence[str]) -> bool:
    autorises = formats or ["iso"]
    for format_date in autorises:
        if format_date == "iso" and len(valeur) == 10:
            try:
                date.fromisoformat(valeur)
                return True
            except ValueError:
                pass
        if format_date == "fr":
            try:
                datetime.strptime(valeur, FORMAT_DATE_FR)
                return True
            except ValueError:
                pass
    return False


def _decimal_valide(valeur: str) -> Decimal | None:
    texte = valeur.replace(" ", "").replace("\u202f", "").replace("\u00a0", "")
    if not MOTIF_DECIMAL.match(texte):
        return None
    try:
        return Decimal(texte.replace(",", "."))
    except InvalidOperation:
        return None


def _controler_valeur(champ: ChampContrat, valeur: str) -> tuple[str, str] | None:
    """Contrôle une valeur non vide ; renvoie (catégorie, message) ou None."""
    if champ.max_length is not None and len(valeur) > champ.max_length:
        return (
            "longueur_invalide",
            f"Longueur {len(valeur)} supérieure au maximum {champ.max_length}",
        )
    if champ.enum is not None and valeur not in champ.enum:
        return (
            "domaine_invalide",
            f"Valeur absente du domaine autorisé ({', '.join(champ.enum)})",
        )
    if champ.pattern is not None and re.fullmatch(champ.pattern, valeur) is None:
        return ("format_invalide", f"Valeur non conforme au motif {champ.pattern}")
    if champ.format == "email" and MOTIF_EMAIL.match(valeur) is None:
        return ("format_invalide", "Adresse e-mail invalide")

    if champ.type == "string":
        return None
    if champ.type == "integer":
        if not MOTIF_ENTIER.match(valeur):
            return ("type_invalide", "Entier attendu")
        nombre_entier = int(valeur)
        if champ.minimum is not None and nombre_entier < champ.minimum:
            return ("borne_invalide", f"Valeur inférieure au minimum {champ.minimum}")
        if champ.maximum is not None and nombre_entier > champ.maximum:
            return ("borne_invalide", f"Valeur supérieure au maximum {champ.maximum}")
        return None
    if champ.type == "decimal":
        nombre_decimal = _decimal_valide(valeur)
        if nombre_decimal is None:
            return ("type_invalide", "Nombre décimal attendu")
        if champ.minimum is not None and nombre_decimal < Decimal(str(champ.minimum)):
            return ("borne_invalide", f"Valeur inférieure au minimum {champ.minimum}")
        if champ.maximum is not None and nombre_decimal > Decimal(str(champ.maximum)):
            return ("borne_invalide", f"Valeur supérieure au maximum {champ.maximum}")
        if champ.max_digits is not None:
            chiffres = len(nombre_decimal.as_tuple().digits)
            if chiffres > champ.max_digits:
                return (
                    "borne_invalide",
                    f"Nombre de chiffres {chiffres} supérieur au maximum {champ.max_digits}",
                )
        if champ.decimal_places is not None:
            exposant = nombre_decimal.as_tuple().exponent
            decimales = -exposant if isinstance(exposant, int) and exposant < 0 else 0
            if decimales > champ.decimal_places:
                return (
                    "borne_invalide",
                    f"Décimales {decimales} supérieures au maximum {champ.decimal_places}",
                )
        return None
    if champ.type == "date":
        if not _date_valide(valeur, champ.formats or ["iso"]):
            attendus = " ou ".join(champ.formats or ["iso"])
            return ("format_invalide", f"Date invalide (format attendu : {attendus})")
        return None
    return None  # pragma: no cover - type fermé par le contrat


def detecter_derive(
    contrat: Contrat,
    colonnes: Sequence[str],
    lignes: Sequence[Mapping[str, Any]],
    fichier: str | None = None,
) -> RapportDerive:
    """Compare colonnes et valeurs reçues au contrat et produit un rapport."""
    colonnes_recues = [str(colonne) for colonne in colonnes]
    noms_contrat = contrat.noms_champs
    ecarts: list[Ecart] = []

    for champ in contrat.fields:
        if champ.name not in colonnes_recues:
            ecarts.append(
                Ecart(
                    categorie="champ_manquant",
                    champ=champ.name,
                    nombre=1,
                    message=(
                        f"Champ {'obligatoire' if champ.required else 'attendu'} absent "
                        "des colonnes reçues"
                    ),
                    gravite="erreur" if champ.required else "avertissement",
                )
            )
    for colonne in colonnes_recues:
        if colonne not in noms_contrat:
            ecarts.append(
                Ecart(
                    categorie="champ_inattendu",
                    champ=colonne,
                    nombre=1,
                    message="Colonne absente du contrat",
                    gravite="avertissement",
                )
            )

    for champ in contrat.fields:
        if champ.name not in colonnes_recues:
            continue
        comptes: dict[tuple[str, str], int] = {}
        exemples: dict[tuple[str, str], list[str]] = {}
        for ligne in lignes:
            brut = ligne.get(champ.name)
            valeur = _texte(brut).strip()
            if valeur == "":
                if champ.required:
                    cle = ("valeur_obligatoire_manquante", "Valeur obligatoire absente ou vide")
                    comptes[cle] = comptes.get(cle, 0) + 1
                    exemples.setdefault(cle, [])
                continue
            resultat = _controler_valeur(champ, valeur)
            if resultat is not None:
                comptes[resultat] = comptes.get(resultat, 0) + 1
                exemples.setdefault(resultat, [])
                if len(exemples[resultat]) < MAX_EXEMPLES and valeur not in exemples[resultat]:
                    exemples[resultat].append(valeur[:80])
        for (categorie, message), nombre in comptes.items():
            ecarts.append(
                Ecart(
                    categorie=categorie,
                    champ=champ.name,
                    nombre=nombre,
                    message=message,
                    exemples=exemples[(categorie, message)],
                )
            )

    return RapportDerive(
        contrat=contrat.contract,
        version=contrat.version,
        entite=contrat.entity,
        fichier=fichier,
        colonnes_recues=colonnes_recues,
        lignes_analysees=len(lignes),
        ecarts=ecarts,
    )


def detecter_derive_fichier(contrat: Contrat, chemin: str | Path) -> RapportDerive:
    """Lit un fichier CSV/XLSX reçu et détecte sa dérive par rapport au contrat."""
    fichier = Path(chemin)
    lu = lire_fichier(fichier, attendues=())
    lignes = [ligne for _, ligne in lu.rows]
    return detecter_derive(contrat, lu.columns, lignes, fichier=str(fichier))
