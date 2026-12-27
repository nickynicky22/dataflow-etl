"""Indicateurs qualité calculés pour un pipeline_run donné.

Calcule lignes lues, valides, rejetées, taux de rejet par règle et par champ,
ainsi que le décompte des avertissements. Le résultat est exposé dans le
rapport du run (``pipeline_runs.quality_report``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ImportFile, RawRecord, RejectedRecord, StagedRecord
from app.quality.rules import REGLES, get_regle


@dataclass
class RuleIndicator:
    """Taux de rejet associé à une règle."""

    code: str
    label: str
    severity: str
    count: int
    rate: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "label": self.label,
            "severity": self.severity,
            "count": self.count,
            "rate": self.rate,
        }


@dataclass
class FieldIndicator:
    """Taux de rejet associé à un champ."""

    field_name: str
    count: int
    rate: float

    def to_dict(self) -> dict[str, Any]:
        return {"field": self.field_name, "count": self.count, "rate": self.rate}


@dataclass
class QualityIndicators:
    """Indicateurs qualité d'un run."""

    run_id: int
    rows_read: int = 0
    rows_valid: int = 0
    rows_rejected: int = 0
    rejection_rate: float = 0.0
    by_rule: dict[str, RuleIndicator] = field(default_factory=dict)
    by_field: dict[str, FieldIndicator] = field(default_factory=dict)
    warnings_count: int = 0
    warnings_by_rule: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convertit les indicateurs en dictionnaire sérialisable."""
        return {
            "run_id": self.run_id,
            "rows_read": self.rows_read,
            "rows_valid": self.rows_valid,
            "rows_rejected": self.rows_rejected,
            "rejection_rate": self.rejection_rate,
            "by_rule": {code: ind.to_dict() for code, ind in self.by_rule.items()},
            "by_field": {nom: ind.to_dict() for nom, ind in self.by_field.items()},
            "warnings_count": self.warnings_count,
            "warnings_by_rule": dict(self.warnings_by_rule),
        }


def _taux(valeur: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(valeur / total, 6)


def calculer_indicateurs(session: Session, run_id: int) -> QualityIndicators:
    """Calcule les indicateurs qualité d'un run à partir de la base."""
    rows_read = int(
        session.scalar(
            select(func.count(RawRecord.id))
            .join(ImportFile, RawRecord.file_id == ImportFile.id)
            .where(ImportFile.run_id == run_id)
        )
        or 0
    )
    rows_valid = int(
        session.scalar(select(func.count(StagedRecord.id)).where(StagedRecord.run_id == run_id))
        or 0
    )

    rejets = session.execute(
        select(
            RejectedRecord.raw_record_id,
            RejectedRecord.rule_code,
            RejectedRecord.field_name,
        ).where(
            RejectedRecord.run_id == run_id,
            RejectedRecord.raw_record_id.is_not(None),
        )
    ).all()
    lignes_rejetees = {ligne.raw_record_id for ligne in rejets}

    comptes_regle: dict[str, int] = {}
    comptes_champ: dict[str, int] = {}
    for rejet in rejets:
        code = rejet.rule_code or "INCONNU"
        comptes_regle[code] = comptes_regle.get(code, 0) + 1
        champ = rejet.field_name or "inconnu"
        comptes_champ[champ] = comptes_champ.get(champ, 0) + 1

    by_rule: dict[str, RuleIndicator] = {}
    for regle_catalogue in REGLES:
        count = comptes_regle.get(regle_catalogue.code, 0)
        by_rule[regle_catalogue.code] = RuleIndicator(
            code=regle_catalogue.code,
            label=regle_catalogue.libelle,
            severity=regle_catalogue.severite,
            count=count,
            rate=_taux(count, rows_read),
        )
    for code, count in comptes_regle.items():
        if code not in by_rule:
            regle_hors_catalogue = get_regle(code)
            by_rule[code] = RuleIndicator(
                code=code,
                label=regle_hors_catalogue.libelle if regle_hors_catalogue else code,
                severity=regle_hors_catalogue.severite if regle_hors_catalogue else "bloquante",
                count=count,
                rate=_taux(count, rows_read),
            )

    by_field: dict[str, FieldIndicator] = {}
    for champ, count in sorted(comptes_champ.items()):
        by_field[champ] = FieldIndicator(
            field_name=champ, count=count, rate=_taux(count, rows_read)
        )

    avertissements: dict[str, int] = {
        regle_avertissement.code: 0
        for regle_avertissement in REGLES
        if not regle_avertissement.bloquante
    }
    warnings_count = 0
    staged = session.scalars(select(StagedRecord).where(StagedRecord.run_id == run_id)).all()
    for enregistrement in staged:
        for alerte in enregistrement.quality_warnings:
            code_alerte = str(alerte.get("code", "INCONNU"))
            avertissements[code_alerte] = avertissements.get(code_alerte, 0) + 1
            warnings_count += 1

    warnings_by_rule: dict[str, dict[str, Any]] = {}
    for code, count in avertissements.items():
        regle_alerte = get_regle(code)
        warnings_by_rule[code] = {
            "label": regle_alerte.libelle if regle_alerte else code,
            "count": count,
            "rate": _taux(count, rows_read),
        }

    return QualityIndicators(
        run_id=run_id,
        rows_read=rows_read,
        rows_valid=rows_valid,
        rows_rejected=len(lignes_rejetees),
        rejection_rate=_taux(len(lignes_rejetees), rows_read),
        by_rule=by_rule,
        by_field=by_field,
        warnings_count=warnings_count,
        warnings_by_rule=warnings_by_rule,
    )
