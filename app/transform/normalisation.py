"""Fonctions de normalisation utilisées avant la validation Pydantic."""

from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

ESPACES_INVISIBLES = ("\u00a0", "\u202f")
FORMATS_DATE = ("%Y-%m-%d", "%d/%m/%Y")
MOTIF_ENTIER = re.compile(r"^[+-]?\d+$")


def nettoyer_chaine(valeur: Any) -> str:
    """Convertit en texte, remplace les espaces insécables et supprime les bords."""
    if valeur is None:
        return ""
    texte = str(valeur)
    for espace in ESPACES_INVISIBLES:
        texte = texte.replace(espace, " ")
    return texte.strip()


def normaliser_texte_optionnel(valeur: Any) -> str | None:
    """Nettoie un texte optionnel ; une chaîne vide devient None."""
    texte = nettoyer_chaine(valeur)
    return texte or None


def normaliser_email(valeur: Any) -> str | None:
    """Nettoie un e-mail et le passe en minuscules."""
    texte = nettoyer_chaine(valeur).lower()
    return texte or None


def hacher_email(email: str) -> str:
    """Retourne l'empreinte SHA-256 d'un e-mail déjà normalisé."""
    return hashlib.sha256(email.encode("utf-8")).hexdigest()


def parse_date(valeur: Any) -> date | None:
    """Analyse une date ISO (AAAA-MM-JJ) ou française (JJ/MM/AAAA)."""
    texte = nettoyer_chaine(valeur)
    if not texte:
        return None
    for format_date in FORMATS_DATE:
        try:
            return datetime.strptime(texte, format_date).date()
        except ValueError:
            continue
    return None


def est_date_iso(valeur: Any) -> bool:
    """Vrai si la valeur est une date ISO 8601 réelle, sans espaces parasites."""
    texte = nettoyer_chaine(valeur)
    if texte != str(valeur).strip():
        return False
    try:
        datetime.strptime(texte, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def est_date_fr(valeur: Any) -> bool:
    """Vrai si la valeur est une date JJ/MM/AAAA réelle."""
    texte = nettoyer_chaine(valeur)
    try:
        datetime.strptime(texte, "%d/%m/%Y")
    except ValueError:
        return False
    return True


def parse_decimal(valeur: Any) -> Decimal | None:
    """Analyse un nombre décimal avec séparateurs de milliers et virgule décimale.

    Exemples acceptés : ``12.50``, ``12,50``, ``1 234,50``, ``1,234.50``,
    ``1.234,50``. Renvoie None si la valeur n'est pas numérique.
    """
    texte = nettoyer_chaine(valeur).replace(" ", "")
    if not texte:
        return None
    texte = texte.replace("_", "")

    if "," in texte and "." in texte:
        if texte.rfind(",") > texte.rfind("."):
            texte = texte.replace(".", "").replace(",", ".")
        else:
            texte = texte.replace(",", "")
    elif "," in texte:
        parties = texte.split(",")
        if len(parties) == 2 and 1 <= len(parties[1]) <= 2:
            texte = texte.replace(",", ".")
        else:
            texte = texte.replace(",", "")
    elif texte.count(".") > 1:
        parties = texte.split(".")
        if len(parties[-1]) == 3 and all(len(partie) == 3 for partie in parties[1:]):
            texte = texte.replace(".", "")
        else:
            texte = "".join(parties[:-1]) + "." + parties[-1]

    if not MOTIF_ENTIER.match(texte) and not re.match(r"^[+-]?(\d+\.\d*|\.\d+)$", texte):
        return None
    try:
        nombre = Decimal(texte)
    except InvalidOperation:
        return None
    if not nombre.is_finite():
        return None
    return nombre


def parse_quantite(valeur: Any) -> int | None:
    """Analyse une quantité entière (espaces et séparateurs de milliers tolérés)."""
    nombre = parse_decimal(valeur)
    if nombre is None:
        return None
    if nombre != nombre.to_integral_value():
        return None
    return int(nombre)


def normaliser_devise(valeur: Any) -> str:
    """Supprime les espaces et passe une devise en majuscules."""
    return nettoyer_chaine(valeur).upper()
