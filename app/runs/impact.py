"""Vue d'impact : données touchées par un fichier, une règle ou un contrat.

Les requêtes réutilisent les modèles et la détection de dérive existante. La
page répond à trois questions concrètes : que touche un rejeu de fichier,
que touche une correction de règle, que touche un changement de contrat.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import ColumnElement, false, func, or_, select
from sqlalchemy.orm import Session

from app.contracts import ContractError, Contrat, charger_contrat, detecter_derive
from app.models import (
    ImportFile,
    PipelineRun,
    RawRecord,
    RejectedRecord,
    Sale,
    StagedRecord,
)
from app.quality.rules import get_regle

MAX_VENTES = 50
MAX_REJETS = 100
MAX_FICHIERS_CONTRAT = 20
MAX_LIGNES_CONTRAT = 200
MOTIF_REGLE = re.compile(r"^Q\d+$")


def _ventes_des_runs(run_ids: set[int]) -> ColumnElement[bool]:
    """Condition SQL : ventes rattachées à l'un de ces runs (faux si aucun)."""
    if not run_ids:
        return false()
    return Sale.run_id.in_(sorted(run_ids))


@dataclass
class ImpactFichier:
    """Ce qu'un fichier importé a produit : runs, rejets et ventes."""

    fichier: ImportFile
    runs: list[PipelineRun] = field(default_factory=list)
    rejets_par_regle: list[tuple[str, int]] = field(default_factory=list)
    ventes: list[Sale] = field(default_factory=list)
    nb_ventes: int = 0
    nb_bruts: int = 0
    nb_valides: int = 0


@dataclass
class ImpactRegle:
    """Ce qu'une règle qualité a rejeté et les fichiers concernés."""

    code: str
    libelle: str
    severite: str
    rejets: list[RejectedRecord] = field(default_factory=list)
    nb_rejets: int = 0
    fichiers: list[tuple[ImportFile, int]] = field(default_factory=list)
    nb_runs: int = 0
    nb_ventes: int = 0
    nb_bruts: int = 0


@dataclass(frozen=True)
class EcartObserve:
    """Écart de dérive agrégé sur les fichiers observés."""

    categorie: str
    champ: str
    gravite: str
    nombre: int
    message: str
    fichiers: list[str]
    exemples: list[str]


@dataclass
class ImpactContrat:
    """Écarts observés entre un contrat versionné et les données stockées."""

    contrat: Contrat
    fichiers_analyses: int = 0
    lignes_analysees: int = 0
    ecarts: list[EcartObserve] = field(default_factory=list)
    regles_liees: list[tuple[str, str, int]] = field(default_factory=list)


def impact_fichier(session: Session, file_id: int) -> ImpactFichier | None:
    """Liste les runs, rejets et ventes issus d'un fichier importé."""
    fichier = session.get(ImportFile, file_id)
    if fichier is None:
        return None

    ids_stagees = select(StagedRecord.id).where(StagedRecord.file_id == fichier.id)
    run_ids = {
        identifiant
        for identifiant in session.scalars(
            select(Sale.run_id).where(
                or_(
                    Sale.staged_record_id.in_(ids_stagees),
                    Sale.run_id == fichier.run_id,
                )
            )
        ).all()
        if identifiant is not None
    }
    if fichier.run_id is not None:
        run_ids.add(fichier.run_id)
    runs = (
        list(
            session.scalars(
                select(PipelineRun)
                .where(PipelineRun.id.in_(sorted(run_ids)))
                .order_by(PipelineRun.id.desc())
            ).all()
        )
        if run_ids
        else []
    )

    rejets_par_regle = [
        (str(code or "INCONNU"), int(nombre))
        for code, nombre in session.execute(
            select(RejectedRecord.rule_code, func.count(RejectedRecord.id))
            .where(RejectedRecord.file_id == fichier.id)
            .group_by(RejectedRecord.rule_code)
            .order_by(func.count(RejectedRecord.id).desc())
        ).all()
    ]
    ventes = list(
        session.scalars(
            select(Sale)
            .where(
                or_(
                    Sale.staged_record_id.in_(ids_stagees),
                    _ventes_des_runs(run_ids),
                )
            )
            .order_by(Sale.id)
            .limit(MAX_VENTES)
        ).all()
    )
    nb_ventes = int(
        session.scalar(
            select(func.count(Sale.id)).where(
                or_(
                    Sale.staged_record_id.in_(ids_stagees),
                    _ventes_des_runs(run_ids),
                )
            )
        )
        or 0
    )
    return ImpactFichier(
        fichier=fichier,
        runs=runs,
        rejets_par_regle=rejets_par_regle,
        ventes=ventes,
        nb_ventes=nb_ventes,
        nb_bruts=int(
            session.scalar(select(func.count(RawRecord.id)).where(RawRecord.file_id == fichier.id))
            or 0
        ),
        nb_valides=int(
            session.scalar(
                select(func.count(StagedRecord.id)).where(StagedRecord.file_id == fichier.id)
            )
            or 0
        ),
    )


def impact_regle(session: Session, code: str) -> ImpactRegle | None:
    """Liste les rejets d'une règle, les fichiers touchés et les ventes à risque."""
    regle = get_regle(code)
    if regle is None:
        return None
    rejets = list(
        session.scalars(
            select(RejectedRecord)
            .where(RejectedRecord.rule_code == code)
            .order_by(RejectedRecord.id.desc())
            .limit(MAX_REJETS)
        ).all()
    )
    nb_rejets = int(
        session.scalar(
            select(func.count(RejectedRecord.id)).where(RejectedRecord.rule_code == code)
        )
        or 0
    )
    fichiers = [
        (fichier, int(nombre))
        for fichier, nombre in session.execute(
            select(ImportFile, func.count(RejectedRecord.id))
            .join(RejectedRecord, RejectedRecord.file_id == ImportFile.id)
            .where(RejectedRecord.rule_code == code)
            .group_by(ImportFile.id)
            .order_by(func.count(RejectedRecord.id).desc())
            .limit(MAX_FICHIERS_CONTRAT)
        ).all()
    ]
    run_ids = {
        identifiant
        for identifiant in session.scalars(
            select(RejectedRecord.run_id).where(RejectedRecord.rule_code == code)
        ).all()
        if identifiant is not None
    }
    nb_ventes = int(
        session.scalar(select(func.count(Sale.id)).where(_ventes_des_runs(run_ids))) or 0
    )
    return ImpactRegle(
        code=code,
        libelle=regle.libelle,
        severite=regle.severite,
        rejets=rejets,
        nb_rejets=nb_rejets,
        fichiers=fichiers,
        nb_runs=len(run_ids),
        nb_ventes=nb_ventes,
        nb_bruts=len({rejet.raw_record_id for rejet in rejets if rejet.raw_record_id is not None}),
    )


def _agreger_ecarts(
    contrat: Contrat,
    fichier: ImportFile,
    lignes: list[dict[str, object]],
) -> tuple[list[tuple[str, str, str, int, str, list[str]]], int]:
    """Détecte la dérive d'un fichier et renvoie des écarts agrégés."""
    rapport = detecter_derive(
        contrat,
        list(fichier.columns_detected),
        lignes,
        fichier=str(fichier.filename),
    )
    agreges: list[tuple[str, str, str, int, str, list[str]]] = []
    for ecart in rapport.ecarts:
        agreges.append(
            (
                ecart.categorie,
                ecart.champ,
                ecart.gravite,
                ecart.nombre,
                ecart.message,
                list(ecart.exemples),
            )
        )
    return agreges, rapport.lignes_analysees


def impact_contrat(session: Session, entite: str) -> ImpactContrat | None:
    """Observe les écarts de dérive entre un contrat et les données stockées."""
    try:
        contrat = charger_contrat(entite)
    except ContractError:
        return None

    fichiers = list(
        session.scalars(
            select(ImportFile).order_by(ImportFile.imported_at.desc()).limit(MAX_FICHIERS_CONTRAT)
        ).all()
    )
    cumul: dict[tuple[str, str, str, str], dict[str, object]] = {}
    lignes_analysees = 0
    for fichier in fichiers:
        lignes: list[dict[str, object]] = []
        if contrat.entity == "vente":
            bruts = session.scalars(
                select(RawRecord)
                .where(RawRecord.file_id == fichier.id)
                .order_by(RawRecord.id)
                .limit(MAX_LIGNES_CONTRAT)
            ).all()
            lignes = [
                dict(brut.payload) if isinstance(brut.payload, dict) else {} for brut in bruts
            ]
        ecarts, analysees = _agreger_ecarts(contrat, fichier, lignes)
        lignes_analysees += analysees
        for categorie, champ, gravite, nombre, message, exemples in ecarts:
            cle = (categorie, champ, gravite, message)
            entree = cumul.setdefault(
                cle,
                {"nombre": 0, "fichiers": [], "exemples": []},
            )
            entree["nombre"] = int(str(entree["nombre"])) + nombre
            noms = entree["fichiers"]
            if isinstance(noms, list) and fichier.filename not in noms:
                noms.append(fichier.filename)
            exemples_cumules = entree["exemples"]
            if isinstance(exemples_cumules, list):
                for exemple in exemples:
                    if len(exemples_cumules) < 5 and exemple not in exemples_cumules:
                        exemples_cumules.append(exemple)

    ecarts_observes = [
        EcartObserve(
            categorie=categorie,
            champ=champ,
            gravite=gravite,
            nombre=int(str(entree["nombre"])),
            message=message,
            fichiers=[str(nom) for nom in entree["fichiers"]]
            if isinstance(entree["fichiers"], list)
            else [],
            exemples=[str(exemple) for exemple in entree["exemples"]]
            if isinstance(entree["exemples"], list)
            else [],
        )
        for (categorie, champ, gravite, message), entree in sorted(cumul.items())
    ]

    codes = sorted(
        {
            code_regle
            for champ in contrat.fields
            for code_regle in champ.rules
            if MOTIF_REGLE.match(code_regle)
        }
    )
    regles_liees: list[tuple[str, str, int]] = []
    if codes:
        comptes = dict(
            session.execute(
                select(RejectedRecord.rule_code, func.count(RejectedRecord.id))
                .where(RejectedRecord.rule_code.in_(codes))
                .group_by(RejectedRecord.rule_code)
            ).all()
        )
        for code in codes:
            regle = get_regle(code)
            regles_liees.append(
                (code, regle.libelle if regle is not None else code, int(comptes.get(code, 0)))
            )
    return ImpactContrat(
        contrat=contrat,
        fichiers_analyses=len(fichiers),
        lignes_analysees=lignes_analysees,
        ecarts=ecarts_observes,
        regles_liees=regles_liees,
    )
