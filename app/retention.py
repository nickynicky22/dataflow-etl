"""Rétention automatisée des fichiers, lignes brutes et runs anciens.

La purge ne supprime que les données plus anciennes que la durée configurée.
Toute donnée encore reliée à une vente conservée est gardée : le fichier, la
ligne brute, la ligne stagée et le run restent lisibles pour la lignée. Le
détail des règles est décrit dans ``docs/retention.md``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.orm import Session

from app.models import ImportFile, PipelineRun, RawRecord, Sale, StagedRecord

TAILLE_LOT = 5000


@dataclass(frozen=True)
class RapportRetention:
    """Résultat d'une passe de rétention (compteurs et éléments gardés)."""

    seuil_fichiers: datetime
    seuil_lignes_brutes: datetime
    seuil_runs: datetime
    fichiers_supprimes: int = 0
    lignes_brutes_supprimees: int = 0
    runs_supprimes: int = 0
    fichiers_gardes_pour_lignee: int = 0
    runs_gardes_pour_lignee: int = 0
    applique: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "applique": self.applique,
            "seuil_fichiers": self.seuil_fichiers.isoformat(),
            "seuil_lignes_brutes": self.seuil_lignes_brutes.isoformat(),
            "seuil_runs": self.seuil_runs.isoformat(),
            "fichiers_supprimes": self.fichiers_supprimes,
            "lignes_brutes_supprimees": self.lignes_brutes_supprimees,
            "runs_supprimes": self.runs_supprimes,
            "fichiers_gardes_pour_lignee": self.fichiers_gardes_pour_lignee,
            "runs_gardes_pour_lignee": self.runs_gardes_pour_lignee,
        }


def _par_lots(identifiants: list[int]) -> list[list[int]]:
    return [
        identifiants[debut : debut + TAILLE_LOT]
        for debut in range(0, len(identifiants), TAILLE_LOT)
    ]


def _fichiers_sans_vente() -> ColumnElement[bool]:
    """Sous-requête : aucune vente conservée ne dépend de ce fichier.

    Une vente peut être reliée directement à sa ligne stagée, ou seulement par
    son run (données chargées avant la lignée). Les deux cas sont couverts.
    """
    vente_directe = (
        select(Sale.id)
        .join(StagedRecord, Sale.staged_record_id == StagedRecord.id)
        .join(RawRecord, StagedRecord.raw_record_id == RawRecord.id)
        .where(RawRecord.file_id == ImportFile.id)
        .exists()
    )
    vente_du_run = select(Sale.id).where(Sale.run_id == ImportFile.run_id).exists()
    return ~or_(vente_directe, vente_du_run)


def _lignes_brutes_sans_vente() -> ColumnElement[bool]:
    """Sous-requête : aucune vente conservée ne dépend de cette ligne brute."""
    vente_directe = (
        select(Sale.id)
        .join(StagedRecord, Sale.staged_record_id == StagedRecord.id)
        .where(StagedRecord.raw_record_id == RawRecord.id)
        .exists()
    )
    vente_du_run = (
        select(Sale.id)
        .join(ImportFile, ImportFile.run_id == Sale.run_id)
        .where(ImportFile.id == RawRecord.file_id)
        .exists()
    )
    return ~or_(vente_directe, vente_du_run)


def purger_retention(
    session: Session,
    *,
    jours_fichiers: int,
    jours_lignes_brutes: int,
    jours_runs: int,
    maintenant: datetime | None = None,
    appliquer: bool = True,
) -> RapportRetention:
    """Supprime les données trop anciennes, en préservant la lignée des ventes.

    Args:
        jours_fichiers: âge maximal des fichiers importés et de leur chaîne.
        jours_lignes_brutes: âge maximal d'une ligne brute isolée.
        jours_runs: âge maximal d'un run non référencé par une vente.
        maintenant: horodatage de référence (utile aux tests).
        appliquer: ``False`` pour un audit à blanc, sans suppression.
    """
    for nom, valeur in (
        ("jours_fichiers", jours_fichiers),
        ("jours_lignes_brutes", jours_lignes_brutes),
        ("jours_runs", jours_runs),
    ):
        if valeur < 0:
            raise ValueError(f"{nom} doit être positif ou nul")
    reference = maintenant or datetime.now(UTC)
    seuil_fichiers = reference - timedelta(days=jours_fichiers)
    seuil_lignes = reference - timedelta(days=jours_lignes_brutes)
    seuil_runs = reference - timedelta(days=jours_runs)

    # 1) Runs anciens sans aucune vente conservée.
    runs_candidates = list(
        session.scalars(
            select(PipelineRun.id).where(
                PipelineRun.created_at < seuil_runs,
                ~select(Sale.id).where(Sale.run_id == PipelineRun.id).exists(),
            )
        ).all()
    )
    total_runs_vieux = int(
        session.scalar(
            select(func.count(PipelineRun.id)).where(PipelineRun.created_at < seuil_runs)
        )
        or 0
    )

    # 2) Fichiers anciens sans vente conservée dans leur chaîne.
    fichiers_candidats = list(
        session.scalars(
            select(ImportFile.id).where(
                ImportFile.imported_at < seuil_fichiers,
                _fichiers_sans_vente(),
            )
        ).all()
    )
    total_fichiers_vieux = int(
        session.scalar(
            select(func.count(ImportFile.id)).where(ImportFile.imported_at < seuil_fichiers)
        )
        or 0
    )

    if appliquer:
        for lot in _par_lots(runs_candidates):
            session.execute(delete(PipelineRun).where(PipelineRun.id.in_(lot)))
        session.commit()
        for lot in _par_lots(fichiers_candidats):
            session.execute(delete(ImportFile).where(ImportFile.id.in_(lot)))
        session.commit()

    # 3) Lignes brutes restantes trop anciennes, sans vente conservée.
    lignes_candidates = list(
        session.scalars(
            select(RawRecord.id).where(
                RawRecord.created_at < seuil_lignes,
                _lignes_brutes_sans_vente(),
            )
        ).all()
    )
    if appliquer:
        for lot in _par_lots(lignes_candidates):
            session.execute(delete(RawRecord).where(RawRecord.id.in_(lot)))
        session.commit()

    return RapportRetention(
        seuil_fichiers=seuil_fichiers,
        seuil_lignes_brutes=seuil_lignes,
        seuil_runs=seuil_runs,
        fichiers_supprimes=len(fichiers_candidats),
        lignes_brutes_supprimees=len(lignes_candidates),
        runs_supprimes=len(runs_candidates),
        fichiers_gardes_pour_lignee=total_fichiers_vieux - len(fichiers_candidats),
        runs_gardes_pour_lignee=total_runs_vieux - len(runs_candidates),
        applique=appliquer,
    )
