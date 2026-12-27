"""Validation d'un fichier sans écriture en base (commande ``dataflow validate``)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.extractors.file_reader import COLONNES_SOURCE, FileImportError, lire_fichier
from app.quality.rules import REGLES, ContexteQualite, evaluer_ligne
from app.transform.models import ClientNormalise, ProduitNormalise, SaleNormalise


@dataclass
class ResultatValidation:
    """Résultat de la validation d'un fichier (sans chargement)."""

    filename: str
    rows_read: int = 0
    rows_valid: int = 0
    rows_rejected: int = 0
    rejection_rate: float = 0.0
    by_rule: dict[str, int] = field(default_factory=dict)
    warnings_count: int = 0
    warnings_by_rule: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "rows_read": self.rows_read,
            "rows_valid": self.rows_valid,
            "rows_rejected": self.rows_rejected,
            "rejection_rate": self.rejection_rate,
            "by_rule": dict(self.by_rule),
            "warnings_count": self.warnings_count,
            "warnings_by_rule": dict(self.warnings_by_rule),
        }


def valider_fichier(chemin: Path | str) -> ResultatValidation:
    """Lit un CSV/XLSX et applique les règles Q1 à Q10 et la validation typée.

    N'écrit rien en base : utile pour un contrôle rapide en local ou en CI.
    """
    fichier = Path(chemin)
    parsed = lire_fichier(fichier, COLONNES_SOURCE)
    if parsed.missing_columns:
        raise FileImportError(
            "Colonnes obligatoires manquantes : " + ", ".join(parsed.missing_columns)
        )

    contexte = ContexteQualite()
    resultat = ResultatValidation(filename=fichier.name, rows_read=parsed.rows_read)
    for regle in REGLES:
        if regle.bloquante:
            resultat.by_rule[regle.code] = 0
        else:
            resultat.warnings_by_rule[regle.code] = 0

    for rejet in parsed.rejected:
        resultat.rows_rejected += 1
        resultat.by_rule["IMPORT"] = resultat.by_rule.get("IMPORT", 0) + 1
        _ = rejet

    for _, payload in parsed.rows:
        resultats = list(evaluer_ligne(payload, contexte))
        bloquants = [paire for paire in resultats if not paire[1].ok and paire[0].bloquante]
        avertissements = [
            paire for paire in resultats if not paire[1].ok and not paire[0].bloquante
        ]
        if bloquants:
            resultat.rows_rejected += 1
            for regle, _ in bloquants:
                resultat.by_rule[regle.code] = resultat.by_rule.get(regle.code, 0) + 1
            continue
        try:
            vente = SaleNormalise.model_validate(payload)
            ClientNormalise.model_validate(
                {
                    "customer_key": vente.customer_key,
                    "name": vente.customer_name,
                    "country": vente.customer_country,
                }
            )
            ProduitNormalise.model_validate(
                {
                    "product_key": vente.product_key,
                    "name": vente.product_name,
                    "category": vente.product_category,
                }
            )
        except ValidationError:
            resultat.rows_rejected += 1
            resultat.by_rule["VALIDATION"] = resultat.by_rule.get("VALIDATION", 0) + 1
            continue
        resultat.rows_valid += 1
        for regle, _ in avertissements:
            resultat.warnings_count += 1
            resultat.warnings_by_rule[regle.code] = resultat.warnings_by_rule.get(regle.code, 0) + 1

    if resultat.rows_read > 0:
        resultat.rejection_rate = round(resultat.rows_rejected / resultat.rows_read, 6)
    return resultat
