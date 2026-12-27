"""Rendu HTML des 5 écrans du MVP (vue d'ensemble, sources, pipeline, runs, détail)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.runs import RunDetail, RunSummary, detail_run, lister_runs
from app.contracts import lister_contrats
from app.models import (
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    RejectedRecord,
    Sale,
)
from app.quality.rules import REGLES, get_regle
from app.runs.impact import (
    ImpactContrat,
    ImpactFichier,
    ImpactRegle,
    impact_contrat,
    impact_fichier,
    impact_regle,
)
from app.runs.parcours import ParcoursDonnee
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

    fichier = session.scalar(
        select(ImportFile).where(ImportFile.run_id == detail.id).order_by(ImportFile.id)
    )
    ventes = session.scalars(
        select(Sale).where(Sale.run_id == detail.id).order_by(Sale.id).limit(10)
    ).all()
    lien_impact = (
        f'<a class="bouton secondaire" href="/ui/impact?file_id={fichier.id}">'
        "Vue d'impact du fichier</a>"
        if fichier is not None
        else ""
    )
    liens_parcours = "".join(
        "<li>"
        f'<a href="/ui/sales/{quote(vente.business_key, safe="")}/lineage">'
        f"{echapper(vente.business_key)}</a>"
        f" — {echapper(vente.amount)} {echapper(vente.currency)}"
        "</li>"
        for vente in ventes
    )
    bloc_parcours = (
        f'<h2>Lignée visuelle d\'une donnée</h2><div class="panneau">'
        f'<ul class="liste-liens">{liens_parcours}</ul>'
        f'<p class="petit-texte">Choisissez une vente pour suivre son parcours complet : '
        f"fichier source → brut → validation → vente → versions SCD2.</p></div>"
        if liens_parcours
        else ""
    )
    contenu = (
        f'<div class="cartes">{cartes}</div>'
        f"{meta}"
        '<div class="boutons">'
        f'<a class="bouton" href="/api/v1/runs/{detail.id}/report.pdf">Rapport qualité (PDF)</a>'
        f'<a class="bouton secondaire" href="/api/v1/runs/{detail.id}/report.html">Rapport qualité (HTML)</a>'
        f'<a class="bouton secondaire" href="/api/v1/runs/{detail.id}/errors.csv">Erreurs (CSV)</a>'
        f"{lien_impact}"
        '<a class="bouton secondaire" href="/ui/runs">Retour à l\'historique</a>'
        "</div>"
        f"{bloc_parcours}"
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


def _etape_parcours(
    numero: int, titre: str, badge: str, details: list[tuple[str, str]], note: str = ""
) -> str:
    lignes = "".join(f"<dt>{echapper(cle)}</dt><dd>{valeur}</dd>" for cle, valeur in details)
    bloc_note = f'<p class="petit-texte">{note}</p>' if note else ""
    return (
        f'<div class="parcours-etape"><div class="parcours-puce">{numero}</div>'
        f'<div class="parcours-carte"><div class="parcours-titre">'
        f"<strong>{echapper(titre)}</strong>{badge}</div>"
        f'<dl class="parcours-details">{lignes}</dl>{bloc_note}</div></div>'
    )


def _fleche(label: str) -> str:
    return (
        '<div class="parcours-fleche" aria-hidden="true">'
        f"<span>↓</span><small>{echapper(label)}</small></div>"
    )


def _details_rejets(parcours: ParcoursDonnee) -> list[tuple[str, str]]:
    details: list[tuple[str, str]] = []
    for rejet in parcours.rejets:
        regle = get_regle(rejet.rule_code or "")
        libelle = regle.libelle if regle is not None else rejet.rule_code or "règle inconnue"
        details.append(
            (
                f"{rejet.rule_code or 'INCONNU'} — {libelle}",
                f"champ {rejet.field_name or '—'}, valeur « {rejet.raw_value or 'vide'} » : "
                f"{rejet.reason}",
            )
        )
    return details or [("Rejet", "Aucun motif enregistré")]


def _etapes_scd2(parcours: ParcoursDonnee) -> tuple[str, str]:
    clients = "".join(
        "<li>"
        f"<strong>{echapper(version.customer_key)}</strong> v{version.version} — "
        f"{echapper(version.name or '—')}, {echapper(version.country or '—')} · "
        f"du {echapper(format_datetime(version.valid_from))} au "
        f"{echapper(format_datetime(version.valid_to))} "
        f"{'<span class="badge success">courante</span>' if version.is_current else ''}"
        "</li>"
        for version in parcours.client_versions
    )
    produits = "".join(
        "<li>"
        f"<strong>{echapper(version.product_key)}</strong> v{version.version} — "
        f"{echapper(version.name or '—')}, {echapper(version.category or '—')} · "
        f"du {echapper(format_datetime(version.valid_from))} au "
        f"{echapper(format_datetime(version.valid_to))} "
        f"{'<span class="badge success">courante</span>' if version.is_current else ''}"
        "</li>"
        for version in parcours.produit_versions
    )
    return (
        clients or '<li class="vide">Aucune version client.</li>',
        produits or '<li class="vide">Aucune version produit.</li>',
    )


def rendre_parcours(session: Session, parcours: ParcoursDonnee) -> str:
    """Écran de lignée visuelle : source → brut → validation → vente → SCD2."""
    del session
    titre_donnee = parcours.business_key or (
        f"ligne brute #{parcours.brut.id}" if parcours.brut is not None else "donnée inconnue"
    )
    etapes: list[str] = []

    if parcours.fichier is not None:
        fichier = parcours.fichier
        details = [
            ("Fichier", echapper(fichier.filename)),
            ("Importé le", echapper(format_datetime(fichier.imported_at))),
            ("Empreinte SHA-256", f"<code>{echapper(fichier.checksum_sha256[:16])}…</code>"),
            ("Statut d'import", badge_statut(fichier.status)),
            ("Lignes lues", _nombre_html(fichier.rows_read)),
        ]
        etapes.append(_etape_parcours(1, "Fichier source", "", details))
    else:
        etapes.append(
            _etape_parcours(
                1,
                "Fichier source",
                "",
                [("Fichier", "Non disponible")],
                "Le fichier d'origine n'est plus stocké (rétention ou lignée incomplète).",
            )
        )

    if parcours.brut is not None:
        brut = parcours.brut
        etapes.append(_fleche("import"))
        etapes.append(
            _etape_parcours(
                2,
                "Enregistrement brut",
                "",
                [
                    ("Identifiant", f"#{brut.id}"),
                    ("Ligne du fichier", str(brut.row_number)),
                    ("Empreinte de ligne", f"<code>{echapper(brut.row_checksum[:16])}…</code>"),
                    ("Reçu le", echapper(format_datetime(brut.created_at))),
                ],
            )
        )
    else:
        etapes.append(_fleche("import"))
        etapes.append(
            _etape_parcours(
                2,
                "Enregistrement brut",
                "",
                [("Enregistrement", "Supprimé")],
                "La ligne brute a été supprimée par la rétention.",
            )
        )

    etapes.append(_fleche("contrôle qualité"))
    if parcours.staged is not None:
        stage = parcours.staged
        avertissements = "".join(
            f"<li>{echapper(alerte.get('code', ''))} — {echapper(alerte.get('message', ''))}</li>"
            for alerte in stage.quality_warnings
        )
        details_stage = [
            ("Statut", '<span class="badge success">validée</span>'),
            ("Ligne", str(stage.row_number)),
            ("Type", echapper(stage.entity_type)),
            (
                "Run",
                f'<a href="/ui/runs/{stage.run_id}">#{stage.run_id}</a>'
                if stage.run_id is not None
                else "—",
            ),
        ]
        etapes.append(
            _etape_parcours(
                3,
                "Ligne validée",
                "",
                details_stage,
                f"Avertissements : {avertissements}" if avertissements else "",
            )
        )
    elif parcours.rejets:
        etapes.append(
            _etape_parcours(
                3,
                "Ligne rejetée",
                '<span class="badge failed">rejetée</span>',
                _details_rejets(parcours),
                "Cette ligne n'est pas chargée dans la table métier. "
                "Corriger la source puis rejouer le fichier.",
            )
        )
    else:
        etapes.append(
            _etape_parcours(
                3,
                "Ligne transformée",
                "",
                [("Statut", "Donnée absente")],
                "Aucune ligne validée ni rejetée n'est enregistrée pour ce brut.",
            )
        )

    etapes.append(_fleche("chargement"))
    if parcours.sale is not None:
        vente = parcours.sale
        etapes.append(
            _etape_parcours(
                4,
                "Table métier — vente",
                '<span class="badge success">chargée</span>',
                [
                    ("Clé métier", f"<code>{echapper(vente.business_key)}</code>"),
                    ("Date de vente", vente.sale_date.isoformat()),
                    ("Quantité", str(vente.quantity)),
                    ("Prix unitaire", f"{echapper(vente.unit_price)} {echapper(vente.currency)}"),
                    ("Montant", f"{echapper(vente.amount)} {echapper(vente.currency)}"),
                    ("Chargé le", echapper(format_datetime(vente.loaded_at))),
                    (
                        "Run d'origine",
                        f'<a href="/ui/runs/{vente.run_id}">#{vente.run_id}</a>'
                        if vente.run_id is not None
                        else "—",
                    ),
                ],
            )
        )
    else:
        etapes.append(
            _etape_parcours(
                4,
                "Table métier — vente",
                "",
                [("Vente", "Aucune")],
                "Aucune vente n'est issue de cette donnée.",
            )
        )

    clients, produits = _etapes_scd2(parcours)
    etapes.append(_fleche("référentiels versionnés"))
    etapes.append(
        _etape_parcours(
            5,
            "Versions SCD2",
            "",
            [
                ("Clients", f'<ul class="liste-liens">{clients}</ul>'),
                ("Produits", f'<ul class="liste-liens">{produits}</ul>'),
            ],
        )
    )

    if parcours.run is not None:
        run = parcours.run
        pipeline_nom = parcours.pipeline.name if parcours.pipeline is not None else "—"
        bandeau = (
            '<div class="panneau">'
            f'<p><strong>Run :</strong> <a href="/ui/runs/{run.id}">#{run.id}</a> · '
            f"<strong>Pipeline :</strong> {echapper(pipeline_nom)} · "
            f"<strong>Statut :</strong> {badge_statut(run.status)} · "
            f"<strong>Origine :</strong> {echapper(run.trigger_origin)}</p>"
            f"<p><strong>Début :</strong> {echapper(format_datetime(run.started_at))} · "
            f"<strong>Fin :</strong> {echapper(format_datetime(run.finished_at))}</p>"
            "</div>"
        )
    else:
        bandeau = (
            '<div class="panneau"><p class="vide">Run introuvable pour cette donnée.</p></div>'
        )

    contenu = (
        f'<div class="panneau"><p><strong>Donnée suivie :</strong> '
        f"<code>{echapper(titre_donnee)}</code></p></div>"
        f"{bandeau}"
        f'<div class="parcours">{"".join(etapes)}</div>'
        '<div class="boutons">'
        '<a class="bouton secondaire" href="/ui/runs">Historique des runs</a>'
        '<a class="bouton secondaire" href="/ui/impact">Vue d\'impact</a>'
        "</div>"
    )
    return page(
        "Parcours d'une donnée",
        contenu,
        actif="/ui/impact",
        sous_titre="Du fichier source à la version SCD2, avec le sens du flux et les informations utiles.",
    )


def _nombre_html(valeur: int) -> str:
    return f"{valeur:,}".replace(",", " ")


def _tableau_fichiers_impact(session: Session) -> str:
    fichiers = session.scalars(
        select(ImportFile).order_by(ImportFile.imported_at.desc()).limit(20)
    ).all()
    if not fichiers:
        return '<p class="vide">Aucun fichier importé. Lancez un run pour commencer.</p>'
    lignes = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?file_id={fichier.id}">{echapper(fichier.filename)}</a></td>'
        f"<td>{echapper(format_datetime(fichier.imported_at))}</td>"
        f'<td class="nombre">{_nombre_html(fichier.rows_read)}</td>'
        f'<td class="nombre">{_nombre_html(fichier.rows_inserted)}</td>'
        f"<td>{badge_statut(fichier.status)}</td>"
        "</tr>"
        for fichier in fichiers
    )
    return (
        "<table><thead><tr><th>Fichier</th><th>Importé le</th>"
        '<th class="nombre">Lues</th><th class="nombre">Brutes</th>'
        "<th>Statut</th></tr></thead><tbody>" + lignes + "</tbody></table>"
    )


def _tableau_regles_impact(session: Session) -> str:
    comptes = dict(
        session.execute(
            select(RejectedRecord.rule_code, func.count(RejectedRecord.id)).group_by(
                RejectedRecord.rule_code
            )
        ).all()
    )
    lignes = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?rule={quote(regle.code, safe="")}">{echapper(regle.code)}</a></td>'
        f"<td>{echapper(regle.libelle)}</td>"
        f"<td>{echapper('bloquante' if regle.bloquante else 'avertissement')}</td>"
        f'<td class="nombre">{_nombre_html(int(comptes.get(regle.code, 0) or 0))}</td>'
        "</tr>"
        for regle in REGLES
    )
    return (
        "<table><thead><tr><th>Code</th><th>Règle</th><th>Sévérité</th>"
        '<th class="nombre">Rejets observés</th></tr></thead><tbody>' + lignes + "</tbody></table>"
    )


def _tableau_contrats_impact() -> str:
    contrats = lister_contrats()
    if not contrats:
        return '<p class="vide">Aucun contrat de données déclaré.</p>'
    lignes = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?contract={quote(entite, safe="")}">{echapper(entite)}</a></td>'
        f'<td class="nombre">{len(versions)}</td>'
        f"<td>v{versions[-1][0]}</td>"
        "</tr>"
        for entite, versions in sorted(contrats.items())
    )
    return (
        '<table><thead><tr><th>Contrat</th><th class="nombre">Versions</th>'
        "<th>Dernière</th></tr></thead><tbody>" + lignes + "</tbody></table>"
    )


def _impact_fichier_html(session: Session, impact: ImpactFichier) -> str:
    fichier = impact.fichier
    runs = "".join(
        "<tr>"
        f'<td><a href="/ui/runs/{run.id}">#{run.id}</a></td>'
        f"<td>{echapper(run.status)}</td>"
        f"<td>{echapper(run.trigger_origin)}</td>"
        f"<td>{echapper(format_datetime(run.started_at))}</td>"
        "</tr>"
        for run in impact.runs
    )
    tableau_runs = (
        "<table><thead><tr><th>Run</th><th>Statut</th><th>Origine</th>"
        "<th>Début</th></tr></thead><tbody>" + runs + "</tbody></table>"
        if impact.runs
        else '<p class="vide">Aucun run lié à ce fichier.</p>'
    )
    rejets = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?rule={quote(code, safe="")}">{echapper(code)}</a></td>'
        f"<td>{echapper(nom_regle(code))}</td>"
        f'<td class="nombre">{_nombre_html(nombre)}</td>'
        "</tr>"
        for code, nombre in impact.rejets_par_regle
    )
    tableau_rejets = (
        "<table><thead><tr><th>Règle</th><th>Libellé</th>"
        '<th class="nombre">Lignes rejetées</th></tr></thead><tbody>' + rejets + "</tbody></table>"
        if impact.rejets_par_regle
        else '<p class="vide">Aucune ligne rejetée pour ce fichier.</p>'
    )
    ventes = "".join(
        "<tr>"
        f'<td><a href="/ui/sales/{quote(vente.business_key, safe="")}/lineage">'
        f"{echapper(vente.business_key)}</a></td>"
        f'<td class="nombre">{echapper(vente.amount)} {echapper(vente.currency)}</td>'
        f"<td>{vente.sale_date.isoformat()}</td>"
        "</tr>"
        for vente in impact.ventes
    )
    tableau_ventes = (
        '<table><thead><tr><th>Vente</th><th class="nombre">Montant</th>'
        "<th>Date</th></tr></thead><tbody>" + ventes + "</tbody></table>"
        if impact.ventes
        else '<p class="vide">Aucune vente issue de ce fichier.</p>'
    )
    note = (
        f'<p class="petit-texte">Affichage limité à {MAX_VENTES_AFFICHEES} ventes '
        f"({_nombre_html(impact.nb_ventes)} au total).</p>"
        if impact.nb_ventes > MAX_VENTES_AFFICHEES
        else ""
    )
    return (
        f'<div class="panneau"><p><strong>Fichier :</strong> {echapper(fichier.filename)} · '
        f"<strong>Empreinte :</strong> <code>{echapper(fichier.checksum_sha256[:16])}…</code> · "
        f"<strong>Importé le :</strong> {echapper(format_datetime(fichier.imported_at))}</p>"
        f"<p><strong>Lignes brutes :</strong> {_nombre_html(impact.nb_bruts)} · "
        f"<strong>Lignes validées :</strong> {_nombre_html(impact.nb_valides)} · "
        f"<strong>Ventes liées :</strong> {_nombre_html(impact.nb_ventes)}</p></div>"
        "<h2>Runs concernés</h2>"
        f'<div class="panneau">{tableau_runs}</div>'
        "<h2>Lignes rejetées par règle</h2>"
        f'<div class="panneau">{tableau_rejets}</div>'
        f"<h2>Ventes issues de ce fichier ({_nombre_html(impact.nb_ventes)})</h2>"
        f'<div class="panneau">{tableau_ventes}{note}</div>'
        '<div class="panneau"><p><strong>Si je rejoue ce fichier :</strong> les ventes '
        "déjà chargées ne sont pas dupliquées (clé métier + empreinte). Les lignes "
        "rejetées restent à corriger dans la source.</p></div>"
    )


MAX_VENTES_AFFICHEES = 50


def nom_regle(code: str) -> str:
    """Libellé lisible d'une règle, ou son code."""
    regle = get_regle(code)
    return regle.libelle if regle is not None else code


def _impact_regle_html(session: Session, impact: ImpactRegle) -> str:
    del session
    fichiers = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?file_id={fichier.id}">{echapper(fichier.filename)}</a></td>'
        f"<td>{echapper(format_datetime(fichier.imported_at))}</td>"
        f'<td class="nombre">{_nombre_html(nombre)}</td>'
        "</tr>"
        for fichier, nombre in impact.fichiers
    )
    tableau_fichiers = (
        "<table><thead><tr><th>Fichier</th><th>Importé le</th>"
        '<th class="nombre">Rejets</th></tr></thead><tbody>' + fichiers + "</tbody></table>"
        if impact.fichiers
        else '<p class="vide">Aucun fichier touché.</p>'
    )
    exemples = "".join(
        "<tr>"
        f"<td>#{rejet.id}</td>"
        f'<td class="nombre">{rejet.row_number if rejet.row_number is not None else "—"}</td>'
        f"<td>{echapper(rejet.field_name or '—')}</td>"
        f"<td>{echapper(rejet.raw_value or 'vide')}</td>"
        f"<td>{echapper(rejet.reason)}</td>"
        f"<td>{'(lignée disponible)' if rejet.raw_record_id else '(brut supprimé)'}</td>"
        "</tr>"
        for rejet in impact.rejets
    )
    tableau_rejets = (
        '<table><thead><tr><th>Rejet</th><th class="nombre">Ligne</th>'
        "<th>Champ</th><th>Valeur</th><th>Motif</th><th>Lignée</th></tr></thead>"
        f"<tbody>{exemples}</tbody></table>"
        if impact.rejets
        else '<p class="vide">Aucun rejet enregistré pour cette règle.</p>'
    )
    return (
        f'<div class="panneau"><p><strong>Règle :</strong> {echapper(impact.code)} — '
        f"{echapper(impact.libelle)} · <strong>Sévérité :</strong> {echapper(impact.severite)}</p>"
        f"<p><strong>Rejets :</strong> {_nombre_html(impact.nb_rejets)} · "
        f"<strong>Fichiers touchés :</strong> {len(impact.fichiers)} · "
        f"<strong>Runs :</strong> {_nombre_html(impact.nb_runs)} · "
        f"<strong>Ventes des runs concernés :</strong> {_nombre_html(impact.nb_ventes)}</p></div>"
        "<h2>Fichiers touchés</h2>"
        f'<div class="panneau">{tableau_fichiers}</div>'
        "<h2>Exemples de lignes rejetées</h2>"
        f'<div class="panneau">{tableau_rejets}</div>'
        '<div class="panneau"><p><strong>Si je corrige cette règle :</strong> seules les '
        "lignes rejetées par cette règle changent de sort. Les ventes déjà chargées "
        "restent identiques tant que la source n'est pas rejouée.</p></div>"
    )


def _impact_contrat_html(impact: ImpactContrat) -> str:
    contrat = impact.contrat
    ecarts = "".join(
        "<tr>"
        f"<td>{echapper(ecart.categorie)}</td>"
        f"<td>{echapper(ecart.champ)}</td>"
        f"<td>{echapper(ecart.gravite)}</td>"
        f'<td class="nombre">{_nombre_html(ecart.nombre)}</td>'
        f"<td>{echapper(ecart.message)}</td>"
        f"<td>{echapper(', '.join(ecart.fichiers[:3]))}</td>"
        "</tr>"
        for ecart in impact.ecarts
    )
    tableau_ecarts = (
        "<table><thead><tr><th>Catégorie</th><th>Champ</th><th>Gravité</th>"
        '<th class="nombre">Nombre</th><th>Message</th><th>Fichiers</th></tr></thead>'
        f"<tbody>{ecarts}</tbody></table>"
        if impact.ecarts
        else f'<p class="vide">Aucun écart observé sur les {impact.fichiers_analyses} '
        "fichier(s) analysé(s).</p>"
    )
    regles = "".join(
        "<tr>"
        f'<td><a href="/ui/impact?rule={quote(code, safe="")}">{echapper(code)}</a></td>'
        f"<td>{echapper(libelle)}</td>"
        f'<td class="nombre">{_nombre_html(nombre)}</td>'
        "</tr>"
        for code, libelle, nombre in impact.regles_liees
    )
    tableau_regles = (
        "<table><thead><tr><th>Règle</th><th>Libellé</th>"
        '<th class="nombre">Rejets observés</th></tr></thead><tbody>' + regles + "</tbody></table>"
        if impact.regles_liees
        else '<p class="vide">Aucune règle qualité liée à ce contrat.</p>'
    )
    return (
        f'<div class="panneau"><p><strong>Contrat :</strong> {echapper(contrat.contract)} '
        f"v{echapper(contrat.version)} ({echapper(contrat.entity)})</p>"
        f"<p>{echapper(contrat.description or '')}</p>"
        f"<p><strong>Fichiers analysés :</strong> {impact.fichiers_analyses} · "
        f"<strong>Lignes analysées :</strong> {_nombre_html(impact.lignes_analysees)} · "
        f"<strong>Écarts distincts :</strong> {len(impact.ecarts)}</p></div>"
        "<h2>Écarts de dérive observés</h2>"
        f'<div class="panneau">{tableau_ecarts}</div>'
        "<h2>Règles qualité liées au contrat</h2>"
        f'<div class="panneau">{tableau_regles}</div>'
        '<div class="panneau"><p><strong>Si je change ce contrat :</strong> les fichiers '
        "dont les colonnes ou les valeurs ne respectent plus les règles du contrat "
        "seront signalés en dérive. Les ventes déjà chargées ne sont pas modifiées ; "
        "un rejeu est nécessaire pour appliquer un nouveau contrat.</p></div>"
    )


def rendre_impact(
    session: Session,
    *,
    file_id: int | None = None,
    rule: str | None = None,
    contract: str | None = None,
) -> str | None:
    """Vue d'impact d'un fichier, d'une règle ou d'un contrat."""
    if file_id is not None:
        impact = impact_fichier(session, file_id)
        if impact is None:
            return None
        contenu = _impact_fichier_html(session, impact)
        titre = f"Impact du fichier — {impact.fichier.filename}"
        sous_titre = "Runs, rejets et ventes concernés par ce fichier importé."
    elif rule is not None:
        impact_regle_donnees = impact_regle(session, rule.strip().upper())
        if impact_regle_donnees is None:
            return None
        contenu = _impact_regle_html(session, impact_regle_donnees)
        titre = f"Impact de la règle {impact_regle_donnees.code}"
        sous_titre = "Lignes rejetées, fichiers touchés et ventes des runs concernés."
    elif contract is not None:
        impact_contrat_donnees = impact_contrat(session, contract.strip())
        if impact_contrat_donnees is None:
            return None
        contenu = _impact_contrat_html(impact_contrat_donnees)
        titre = f"Impact du contrat {impact_contrat_donnees.contrat.contract}"
        sous_titre = "Écarts de dérive observés et règles qualité liées."
    else:
        contenu = (
            '<div class="panneau"><p>Cette page répond à trois questions : '
            "<strong>si je rejoue un fichier</strong>, <strong>si je corrige une règle</strong> "
            "ou <strong>si je change un contrat</strong>, quelles données ou quelles ventes "
            "sont concernées ?</p></div>"
            "<h2>Par fichier importé</h2>"
            f'<div class="panneau">{_tableau_fichiers_impact(session)}</div>'
            "<h2>Par règle qualité</h2>"
            f'<div class="panneau">{_tableau_regles_impact(session)}</div>'
            "<h2>Par contrat de données</h2>"
            f'<div class="panneau">{_tableau_contrats_impact()}</div>'
        )
        titre = "Vue d'impact"
        sous_titre = "Fichiers, règles et contrats : voir ce qui serait touché avant d'agir."
    return page(titre, contenu, actif="/ui/impact", sous_titre=sous_titre)
