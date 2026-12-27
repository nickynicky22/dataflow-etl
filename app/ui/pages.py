"""Rendu HTML des 5 écrans du MVP (vue d'ensemble, sources, pipeline, runs, détail)."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.runs import RunDetail, RunSummary, detail_run, lister_runs
from app.models import DataSource, ImportFile, Pipeline, PipelineRun, Sale
from app.quality.rules import REGLES
from app.ui.layout import page
from app.ui.theme import (
    badge_statut,
    echapper,
    format_datetime,
    format_taux,
)

STATUTS_FILTRE: tuple[str, ...] = ("success", "failed", "partial", "running", "pending")


def _compteur(session: Session, modele: type[Any]) -> int:
    return int(session.scalar(select(func.count()).select_from(modele)) or 0)


def _tableau_runs(runs: list[RunSummary], *, avec_lien: bool = True) -> str:
    if not runs:
        return '<p class="vide">Aucun run enregistré pour le moment.</p>'
    lignes = []
    for run in runs:
        nom = echapper(run.pipeline_name or f"pipeline #{run.pipeline_id}")
        lien = f'<a href="/ui/runs/{run.id}">#{run.id}</a>' if avec_lien else f"#{run.id}"
        lignes.append(
            "<tr>"
            f"<td>{lien}</td>"
            f"<td>{nom}</td>"
            f"<td>{echapper(run.trigger_origin)}</td>"
            f"<td>{badge_statut(run.status)}</td>"
            f'<td class="nombre">{run.volumes.read}</td>'
            f'<td class="nombre">{run.volumes.valid}</td>'
            f'<td class="nombre">{run.volumes.rejected}</td>'
            f'<td class="nombre">{run.volumes.loaded}</td>'
            f"<td>{echapper(format_datetime(run.started_at))}</td>"
            "</tr>"
        )
    return (
        "<table><thead><tr>"
        "<th>Run</th><th>Pipeline</th><th>Origine</th><th>Statut</th>"
        '<th class="nombre">Lues</th><th class="nombre">Valides</th>'
        '<th class="nombre">Rejetées</th><th class="nombre">Chargées</th>'
        "<th>Début</th>"
        "</tr></thead><tbody>" + "".join(lignes) + "</tbody></table>"
    )


def rendre_vue_ensemble(session: Session) -> str:
    """Écran 1 : vue d'ensemble (compteurs, statuts, derniers runs)."""
    runs = lister_runs(session, limit=5, status=None)
    nb_runs = _compteur(session, PipelineRun)
    par_statut = dict(
        session.execute(
            select(PipelineRun.status, func.count(PipelineRun.id)).group_by(PipelineRun.status)
        ).all()
    )
    cartes = [
        ("Sources", _compteur(session, DataSource)),
        ("Pipelines", _compteur(session, Pipeline), "/ui/pipeline"),
        ("Runs", nb_runs, "/ui/runs"),
        ("Fichiers importés", _compteur(session, ImportFile), "/ui/sources"),
        ("Ventes chargées", _compteur(session, Sale), "/ui/pipeline"),
    ]
    blocs_cartes = []
    for libelle, valeur, *lien in cartes:
        interieur = (
            f'<a href="{lien[0]}" style="text-decoration:none;color:inherit">' if lien else ""
        )
        fin = "</a>" if lien else ""
        blocs_cartes.append(
            f'<div class="carte">{interieur}<div class="valeur">{valeur}</div>'
            f'<div class="libelle">{echapper(libelle)}</div>{fin}</div>'
        )
    statuts = " · ".join(
        f"{badge_statut(statut)} {nombre}" for statut, nombre in sorted(par_statut.items())
    )
    contenu = (
        f'<div class="cartes">{"".join(blocs_cartes)}</div>'
        f'<div class="panneau" style="margin-top:1rem"><strong>Répartition des runs :</strong> '
        f"{statuts if statuts else 'aucun run'}</div>"
        "<h2>Derniers runs</h2>"
        f'<div class="panneau">{_tableau_runs(runs)}</div>'
        '<div class="boutons">'
        '<a class="bouton" href="/ui/runs">Tout l\'historique</a>'
        '<a class="bouton secondaire" href="/ui/sources">Voir les sources</a>'
        '<a class="bouton secondaire" href="/ui/pipeline">Voir les pipelines</a>'
        "</div>"
    )
    return page(
        "Vue d'ensemble",
        contenu,
        actif="/ui",
        sous_titre="Suivi synthétique de la collecte, du contrôle qualité et du chargement.",
    )


def rendre_sources(session: Session) -> str:
    """Écran 2 : sources déclarées et leurs pipelines."""
    sources = session.scalars(select(DataSource).order_by(DataSource.name)).all()
    if not sources:
        contenu = (
            '<div class="panneau"><p class="vide">Aucune source déclarée. '
            "Lancez <code>dataflow run</code> pour en créer une.</p></div>"
        )
        return page("Sources", contenu, actif="/ui/sources")
    lignes = []
    for source in sources:
        pipelines = session.scalars(
            select(Pipeline).where(Pipeline.data_source_id == source.id).order_by(Pipeline.name)
        ).all()
        ids_pipelines = [pipeline.id for pipeline in pipelines]
        nb_runs = 0
        dernier: PipelineRun | None = None
        nb_fichiers = 0
        if ids_pipelines:
            nb_runs = int(
                session.scalar(
                    select(func.count(PipelineRun.id)).where(
                        PipelineRun.pipeline_id.in_(ids_pipelines)
                    )
                )
                or 0
            )
            dernier = session.scalar(
                select(PipelineRun)
                .where(PipelineRun.pipeline_id.in_(ids_pipelines))
                .order_by(PipelineRun.id.desc())
                .limit(1)
            )
            nb_fichiers = int(
                session.scalar(
                    select(func.count(ImportFile.id))
                    .join(PipelineRun, ImportFile.run_id == PipelineRun.id)
                    .where(PipelineRun.pipeline_id.in_(ids_pipelines))
                )
                or 0
            )
        noms_pipelines = ", ".join(echapper(pipeline.name) for pipeline in pipelines) or "—"
        etat = badge_statut(dernier.status) + f" #{dernier.id}" if dernier is not None else "—"
        lignes.append(
            "<tr>"
            f"<td><strong>{echapper(source.name)}</strong></td>"
            f"<td>{echapper(source.source_type)}</td>"
            f"<td>{echapper(source.description or '—')}</td>"
            f"<td>{'oui' if source.is_active else 'non'}</td>"
            f"<td>{noms_pipelines}</td>"
            f'<td class="nombre">{nb_runs}</td>'
            f'<td class="nombre">{nb_fichiers}</td>'
            f"<td>{etat}</td>"
            "</tr>"
        )
    contenu = (
        '<div class="panneau"><table><thead><tr>'
        "<th>Source</th><th>Type</th><th>Description</th><th>Active</th>"
        "<th>Pipelines</th>"
        '<th class="nombre">Runs</th><th class="nombre">Fichiers</th>'
        "<th>Dernier run</th>"
        "</tr></thead><tbody>" + "".join(lignes) + "</tbody></table></div>"
    )
    return page(
        "Sources",
        contenu,
        actif="/ui/sources",
        sous_titre="Sources déclarées (fichiers ou API) et volume de traitements associé.",
    )


def rendre_pipeline(session: Session) -> str:
    """Écran 3 : étapes du pipeline, pipelines déclarés et règles qualité."""
    etapes = [
        ("1. Import", "Contrôle du fichier, zone brute et empreinte SHA-256."),
        ("2. Transformation", "Typage Pydantic, normalisation et règles Q1 à Q10."),
        ("3. Chargement", "Upsert idempotent par lot, SCD2 clients et produits."),
        ("4. Suivi", "Volumes, logs, rejets CSV, lignée et rapport qualité."),
    ]
    blocs_etapes = "".join(
        f'<div class="etape"><strong>{echapper(titre)}</strong><span>{echapper(texte)}</span></div>'
        for titre, texte in etapes
    )

    lignes_pipelines = []
    for pipeline, nom_source in session.execute(
        select(Pipeline, DataSource.name)
        .outerjoin(DataSource, Pipeline.data_source_id == DataSource.id)
        .order_by(Pipeline.name)
    ).all():
        dernier = session.scalar(
            select(PipelineRun)
            .where(PipelineRun.pipeline_id == pipeline.id)
            .order_by(PipelineRun.id.desc())
            .limit(1)
        )
        if dernier is not None:
            resume = next(
                (run for run in lister_runs(session, limit=1, status=None) if run.id == dernier.id),
                None,
            )
            statut = badge_statut(dernier.status)
            volumes = (
                f"{resume.volumes.read} lues / {resume.volumes.valid} valides / "
                f"{resume.volumes.rejected} rejetées / {resume.volumes.loaded} chargées"
                if resume is not None
                else "—"
            )
            lien = f'<a href="/ui/runs/{dernier.id}">#{dernier.id}</a>'
        else:
            statut, volumes, lien = "—", "—", "—"
        lignes_pipelines.append(
            "<tr>"
            f"<td><strong>{echapper(pipeline.name)}</strong></td>"
            f"<td>{echapper(nom_source or '—')}</td>"
            f"<td>{echapper(pipeline.description or '—')}</td>"
            f"<td>{lien} {statut}</td>"
            f"<td>{echapper(volumes)}</td>"
            "</tr>"
        )
    tableau_pipelines = (
        "<table><thead><tr><th>Pipeline</th><th>Source</th><th>Description</th>"
        "<th>Dernier run</th><th>Volumes</th></tr></thead><tbody>"
        + "".join(lignes_pipelines)
        + "</tbody></table>"
        if lignes_pipelines
        else '<p class="vide">Aucun pipeline déclaré.</p>'
    )

    lignes_regles = "".join(
        "<tr>"
        f"<td><strong>{echapper(regle.code)}</strong></td>"
        f"<td>{echapper(regle.libelle)}</td>"
        f"<td>{echapper('bloquante' if regle.bloquante else 'avertissement')}</td>"
        "</tr>"
        for regle in REGLES
    )
    contenu = (
        f'<div class="etapes">{blocs_etapes}</div>'
        "<h2>Pipelines</h2>"
        f'<div class="panneau">{tableau_pipelines}</div>'
        f"<h2>Règles qualité ({len(REGLES)})</h2>"
        '<div class="panneau"><table><thead><tr>'
        "<th>Code</th><th>Règle</th><th>Sévérité</th>"
        f"</tr></thead><tbody>{lignes_regles}</tbody></table></div>"
    )
    return page(
        "Pipeline",
        contenu,
        actif="/ui/pipeline",
        sous_titre="Étapes de traitement, pipelines rattachés aux sources et contrôles qualité.",
    )


def rendre_runs(session: Session, statut: str | None = None) -> str:
    """Écran 4 : historique des runs avec filtre de statut."""
    statut_valide = statut if statut in STATUTS_FILTRE else None
    runs = lister_runs(session, limit=100, status=statut_valide)  # type: ignore[arg-type]
    filtres = [
        '<a href="/ui/runs"' + (' class="actif"' if statut_valide is None else "") + ">Tous</a>"
    ]
    for candidat in STATUTS_FILTRE:
        classe = ' class="actif"' if statut_valide == candidat else ""
        filtres.append(f'<a href="/ui/runs?status={candidat}"{classe}>{echapper(candidat)}</a>')
    contenu = (
        f'<div class="filtres">{"".join(filtres)}</div>'
        f'<div class="panneau">{_tableau_runs(runs)}</div>'
    )
    return page(
        "Historique des runs",
        contenu,
        actif="/ui/runs",
        sous_titre="100 runs les plus récents, avec statut et volumes par étape.",
    )


def _tableau_qualite(detail: RunDetail) -> str:
    rapport = detail.quality_report or {}
    blocs = []
    by_rule = rapport.get("by_rule") or {}
    if isinstance(by_rule, dict) and by_rule:
        lignes = []
        for code, valeurs in by_rule.items():
            if not isinstance(valeurs, dict):
                continue
            lignes.append(
                "<tr>"
                f"<td><strong>{echapper(code)}</strong></td>"
                f"<td>{echapper(valeurs.get('label', ''))}</td>"
                f"<td>{echapper(valeurs.get('severity', ''))}</td>"
                f'<td class="nombre">{valeurs.get("count", 0)}</td>'
                f'<td class="nombre">{format_taux(float(valeurs.get("rate", 0)))}</td>'
                "</tr>"
            )
        blocs.append(
            "<table><thead><tr><th>Code</th><th>Règle</th><th>Sévérité</th>"
            '<th class="nombre">Rejets</th><th class="nombre">Taux</th></tr></thead><tbody>'
            + "".join(lignes)
            + "</tbody></table>"
        )
    by_field = rapport.get("by_field") or {}
    if isinstance(by_field, dict) and by_field:
        lignes_champs = "".join(
            "<tr>"
            f"<td>{echapper(valeurs.get('field', champ))}</td>"
            f'<td class="nombre">{valeurs.get("count", 0)}</td>'
            f'<td class="nombre">{format_taux(float(valeurs.get("rate", 0)))}</td>'
            "</tr>"
            for champ, valeurs in sorted(by_field.items())
            if isinstance(valeurs, dict)
        )
        blocs.append(
            "<h2>Rejets par champ</h2>"
            '<div class="panneau"><table><thead><tr><th>Champ</th>'
            '<th class="nombre">Rejets</th><th class="nombre">Taux</th></tr></thead><tbody>'
            f"{lignes_champs}</tbody></table></div>"
        )
    if not blocs:
        return '<p class="vide">Aucun rapport qualité enregistré pour ce run.</p>'
    return "".join(f'<div class="panneau">{bloc}</div>' for bloc in blocs)


def rendre_detail_run(session: Session, run_id: int) -> str | None:
    """Écran 5 : détail d'un run (volumes, qualité, chargement, logs)."""
    try:
        detail = detail_run(run_id, session)
    except HTTPException:
        return None

    kpis = [
        ("Lues", detail.volumes.read),
        ("Valides", detail.volumes.valid),
        ("Rejetées", detail.volumes.rejected),
        ("Chargées", detail.volumes.loaded),
    ]
    cartes = "".join(
        f'<div class="carte"><div class="valeur">{valeur}</div>'
        f'<div class="libelle">{echapper(libelle)}</div></div>'
        for libelle, valeur in kpis
    )
    qualite = detail.quality_report or {}
    resume_qualite = (
        f"Taux de rejet global : <strong>{format_taux(float(qualite.get('rejection_rate', 0)))}</strong> "
        f"— avertissements : <strong>{qualite.get('warnings_count', 0)}</strong>"
    )
    meta = (
        '<div class="panneau">'
        f"<p><strong>Pipeline :</strong> {echapper(detail.pipeline_name or '—')} · "
        f"<strong>Origine :</strong> {echapper(detail.trigger_origin)} · "
        f"<strong>Statut :</strong> {badge_statut(detail.status)}</p>"
        f"<p><strong>Début :</strong> {echapper(format_datetime(detail.started_at))} · "
        f"<strong>Fin :</strong> {echapper(format_datetime(detail.finished_at))} · "
        f"<strong>Corrélation :</strong> <code>{echapper(detail.correlation_id or '—')}</code></p>"
        + (
            f"<p><strong>Erreur :</strong> {echapper(detail.error_message)}</p>"
            if detail.error_message
            else ""
        )
        + "</div>"
    )
    chargement = detail.load_report or {}
    if chargement:
        lignes_chargement = "".join(
            f"<tr><td>{echapper(cle)}</td><td>{echapper(valeur)}</td></tr>"
            for cle, valeur in chargement.items()
            if not isinstance(valeur, (dict, list))
        )
        bloc_chargement = (
            "<table><thead><tr><th>Indicateur</th><th>Valeur</th></tr></thead>"
            f"<tbody>{lignes_chargement}</tbody></table>"
        )
    else:
        bloc_chargement = '<p class="vide">Aucun rapport de chargement.</p>'

    if detail.failed_batches:
        lots = "".join(
            f'<li><span class="mono">{echapper(lot)}</span></li>' for lot in detail.failed_batches
        )
        bloc_lots = f'<h2>Lots en échec ({len(detail.failed_batches)})</h2><div class="panneau"><ul>{lots}</ul></div>'
    else:
        bloc_lots = ""

    logs = "".join(
        "<li>"
        f'<div class="meta">{echapper(entree.get("timestamp", ""))} · '
        f"{echapper(entree.get('event', ''))} · {echapper(entree.get('level', ''))}</div>"
        f"{echapper(entree.get('message', ''))}"
        "</li>"
        for entree in detail.logs
    )
    bloc_logs = (
        f'<div class="panneau"><ul class="logs">{logs}</ul></div>'
        if logs
        else '<p class="vide">Aucun log pour ce run.</p>'
    )

    contenu = (
        f'<div class="cartes">{cartes}</div>'
        f"{meta}"
        '<div class="boutons">'
        f'<a class="bouton" href="/api/v1/runs/{detail.id}/report.pdf">Rapport qualité (PDF)</a>'
        f'<a class="bouton secondaire" href="/api/v1/runs/{detail.id}/report.html">Rapport qualité (HTML)</a>'
        f'<a class="bouton secondaire" href="/api/v1/runs/{detail.id}/errors.csv">Erreurs (CSV)</a>'
        '<a class="bouton secondaire" href="/ui/runs">Retour à l\'historique</a>'
        "</div>"
        f'<h2>Qualité</h2><div class="panneau">{resume_qualite}</div>'
        f"{_tableau_qualite(detail)}"
        "<h2>Chargement</h2>"
        f'<div class="panneau">{bloc_chargement}</div>'
        f"{bloc_lots}"
        f"<h2>Logs du run ({len(detail.logs)})</h2>"
        f"{bloc_logs}"
    )
    return page(
        f"Run #{detail.id}",
        contenu,
        actif="/ui/runs",
        sous_titre="Détail complet : volumes, indicateurs qualité, chargement et journal.",
    )
