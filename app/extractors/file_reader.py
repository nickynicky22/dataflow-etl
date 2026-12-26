"""Lecture et validation structurelle des fichiers CSV et XLSX.

Vérifie l'extension, la taille maximale (50 Mo), détecte l'encodage, le
séparateur et la feuille, lit l'en-tête et contrôle la présence des colonnes
attendues. Les lignes mal formées sont isolées avec un motif lisible.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

TAILLE_MAX_OCTETS = 50 * 1024 * 1024
EXTENSIONS_AUTORISEES = (".csv", ".xlsx")
ENCODAGES_CSV = ("utf-8-sig", "utf-8", "cp1252", "latin-1")
SEPARATEURS_CSV = ",;\t|"

COLONNES_SOURCE: tuple[str, ...] = (
    "transaction_id",
    "source_id",
    "sale_date",
    "quantity",
    "unit_price",
    "currency",
    "customer_key",
    "product_key",
    "customer_name",
    "customer_country",
    "product_name",
    "product_category",
)


class FileImportError(ValueError):
    """Erreur de validation bloquante d'un fichier à importer."""


@dataclass(frozen=True)
class RowRejection:
    """Ligne rejetée par la validation structurelle."""

    row_number: int
    rule_code: str
    reason: str
    payload: dict[str, Any]


@dataclass
class ParsedFile:
    """Résultat de la lecture d'un fichier."""

    path: Path
    extension: str
    columns: list[str]
    rows: list[tuple[int, dict[str, str]]] = field(default_factory=list)
    rejected: list[RowRejection] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    extra_columns: list[str] = field(default_factory=list)
    encoding: str | None = None
    delimiter: str | None = None
    sheet_name: str | None = None

    @property
    def rows_read(self) -> int:
        return len(self.rows) + len(self.rejected)


def controler_fichier(chemin: Path) -> str:
    """Vérifie l'existence, l'extension et la taille ; renvoie l'extension."""
    if not chemin.exists():
        raise FileImportError(f"Fichier introuvable : {chemin}")
    if not chemin.is_file():
        raise FileImportError(f"Le chemin n'est pas un fichier : {chemin}")
    extension = chemin.suffix.lower()
    if extension not in EXTENSIONS_AUTORISEES:
        raise FileImportError(f"Extension non autorisée {extension!r} ; attendu : .csv ou .xlsx")
    taille = chemin.stat().st_size
    if taille > TAILLE_MAX_OCTETS:
        raise FileImportError(
            f"Fichier trop volumineux ({taille} octets) ; maximum {TAILLE_MAX_OCTETS} octets"
        )
    return extension


def calculer_checksum(chemin: Path) -> str:
    """Calcule l'empreinte SHA-256 d'un fichier par blocs."""
    empreinte = hashlib.sha256()
    with chemin.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def checksum_ligne(ligne: dict[str, Any]) -> str:
    """Calcule l'empreinte SHA-256 canonique d'une ligne."""
    import json

    contenu = json.dumps(ligne, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(contenu.encode("utf-8")).hexdigest()


def detecter_colonnes(
    colonnes: Sequence[str], attendues: Sequence[str]
) -> tuple[list[str], list[str]]:
    """Renvoie (colonnes manquantes, colonnes supplémentaires)."""
    manquantes = [colonne for colonne in attendues if colonne not in colonnes]
    supplementaires = [colonne for colonne in colonnes if colonne not in attendues]
    return manquantes, supplementaires


def _detecter_encodage(donnees: bytes) -> tuple[str, str]:
    """Renvoie (encodage retenu, contenu décodé)."""
    if donnees.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", donnees.decode("utf-8-sig")
    for encodage in ("utf-8", "cp1252", "latin-1"):
        try:
            return encodage, donnees.decode(encodage)
        except UnicodeDecodeError:
            continue
    return "latin-1", donnees.decode("latin-1", errors="replace")


def _detecter_separateur(texte: str) -> str:
    """Détecte le séparateur CSV, avec repli sur la virgule."""
    echantillon = "\n".join(texte.splitlines()[:20])
    if echantillon.strip():
        try:
            dialecte = csv.Sniffer().sniff(echantillon, delimiters=SEPARATEURS_CSV)
            if dialecte.delimiter in SEPARATEURS_CSV:
                return dialecte.delimiter
        except csv.Error:
            pass
    premiere_ligne = echantillon.splitlines()[0] if echantillon.splitlines() else ""
    for separateur in SEPARATEURS_CSV:
        if separateur in premiere_ligne:
            return separateur
    return ","


def _normaliser_entete(valeurs: Sequence[Any]) -> list[str]:
    return [str(valeur).strip() if valeur is not None else "" for valeur in valeurs]


def read_csv(chemin: Path, attendues: Sequence[str] = COLONNES_SOURCE) -> ParsedFile:
    """Lit un fichier CSV (encodage et séparateur détectés)."""
    donnees = chemin.read_bytes()
    if not donnees.strip():
        raise FileImportError("Le fichier CSV est vide")
    encodage, texte = _detecter_encodage(donnees)
    separateur = _detecter_separateur(texte)
    lecteur = csv.reader(io.StringIO(texte, newline=""), delimiter=separateur)

    lignes = list(lecteur)
    if not lignes:
        raise FileImportError("Le fichier CSV ne contient aucun en-tête")

    entete = _normaliser_entete(lignes[0])
    manquantes, supplementaires = detecter_colonnes(entete, attendues)
    resultat = ParsedFile(
        path=chemin,
        extension=".csv",
        columns=entete,
        encoding=encodage,
        delimiter=separateur,
        missing_columns=manquantes,
        extra_columns=supplementaires,
    )
    if manquantes:
        return resultat

    for index, valeurs in enumerate(lignes[1:], start=2):
        if all(str(valeur).strip() == "" for valeur in valeurs):
            continue
        if len(valeurs) != len(entete):
            payload = dict(zip(entete, valeurs, strict=False))
            resultat.rejected.append(
                RowRejection(
                    row_number=index,
                    rule_code="IMPORT_COLONNES",
                    reason=(
                        f"Nombre de colonnes incorrect : {len(valeurs)} au lieu de {len(entete)}"
                    ),
                    payload=payload,
                )
            )
            continue
        resultat.rows.append((index, dict(zip(entete, valeurs, strict=True))))
    return resultat


def _valeur_texte(valeur: Any) -> str:
    if valeur is None:
        return ""
    if isinstance(valeur, datetime):
        return valeur.isoformat()
    if isinstance(valeur, date):
        return valeur.isoformat()
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur)


def read_xlsx(
    chemin: Path,
    attendues: Sequence[str] = COLONNES_SOURCE,
    sheet_name: str | None = None,
) -> ParsedFile:
    """Lit une feuille d'un classeur XLSX."""
    classeur = load_workbook(filename=chemin, read_only=True, data_only=True)
    try:
        if sheet_name is None:
            feuille = classeur.active
            if feuille is None:
                raise FileImportError("Le classeur XLSX ne contient aucune feuille")
            nom_feuille = feuille.title
        else:
            if sheet_name not in classeur.sheetnames:
                raise FileImportError(
                    f"Feuille {sheet_name!r} introuvable ; feuilles : {classeur.sheetnames}"
                )
            feuille = classeur[sheet_name]
            nom_feuille = sheet_name

        lignes = [
            [_valeur_texte(cellule) for cellule in ligne]
            for ligne in feuille.iter_rows(values_only=True)
        ]
    finally:
        classeur.close()

    if not lignes:
        raise FileImportError("La feuille XLSX est vide")

    entete = [valeur.strip() for valeur in lignes[0]]
    while entete and entete[-1] == "":
        entete.pop()
    manquantes, supplementaires = detecter_colonnes(entete, attendues)
    resultat = ParsedFile(
        path=chemin,
        extension=".xlsx",
        columns=entete,
        sheet_name=nom_feuille,
        missing_columns=manquantes,
        extra_columns=supplementaires,
    )
    if manquantes:
        return resultat

    for index, valeurs in enumerate(lignes[1:], start=2):
        valeurs = list(valeurs)
        if len(valeurs) > len(entete) and all(
            str(valeur).strip() == "" for valeur in valeurs[len(entete) :]
        ):
            valeurs = valeurs[: len(entete)]
        if all(str(valeur).strip() == "" for valeur in valeurs):
            continue
        if len(valeurs) != len(entete):
            payload = dict(zip(entete, valeurs, strict=False))
            resultat.rejected.append(
                RowRejection(
                    row_number=index,
                    rule_code="IMPORT_COLONNES",
                    reason=(
                        f"Nombre de colonnes incorrect : {len(valeurs)} au lieu de {len(entete)}"
                    ),
                    payload=payload,
                )
            )
            continue
        resultat.rows.append((index, dict(zip(entete, valeurs, strict=True))))
    return resultat


def lire_fichier(
    chemin: Path | str,
    attendues: Sequence[str] = COLONNES_SOURCE,
    sheet_name: str | None = None,
) -> ParsedFile:
    """Contrôle puis lit un fichier CSV ou XLSX."""
    fichier = Path(chemin)
    extension = controler_fichier(fichier)
    if extension == ".csv":
        return read_csv(fichier, attendues)
    return read_xlsx(fichier, attendues, sheet_name)
