"""Écrans principaux : vue d'ensemble, sources, pipeline, historique des runs."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.routes.runs import RunSummary, lister_runs
from app.models import (
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    RejectedRecord,
    Sale,
)
from app.quality.rules import REGLES
from app.runs.suivi import volumes_run
from app.ui.composants import (
    badge,
    cellules_ligne,
    etat_vide,
    graphique_debit,
    kpi,
    nombre,
    onglets,
    statut_libelle,
    tableau,
)
from app.ui.layout import page
from app.ui.pages_detail import rendre_detail_run
from app.ui.pages_impact import rendre_impact, rendre_parcours
from app.ui.theme import echapper, format_datetime

__all__ = [
    "rendre_detail_run",
    "rendre_impact",
    "rendre_parcours",
    "rendre_pipeline",
    "rendre_runs",
    "rendre_sources",
    "rendre_vue_ensemble",
]

STATUTS_FILTRE: tuple[str, ...] = ("success", "failed", "partial", "running", "pending")


def _compteur(session: Session, modele: type[Any]) -> int:
    return int(session.scalar(select(func.count()).select_from(modele)) or 0)


def _percent(valeur: float) -> str:
    return f"{valeur * 100:.1f}".replace(".", ",")


def _tableau_runs(runs: list[RunSummary], *, avec_lien: bool = True) -> str:
    if not runs:
        return etat_vide(
            "Aucun run enregistré pour le moment.",
            "Lancez <code>dataflow run</code> pour créer le premier run.",
        )
    lignes = []
    for run in runs:
        nom = echapper(run.pipeline_name or f"pipeline #{run.pipeline_id}")
        lien = (
            f'<a class="lien-run" href="/ui/runs/{run.id}">#{run.id}</a>'
            if avec_lien
            else f"#{run.id}"
        )
        lignes.append(
            cellules_ligne(
                [
                    (lien, ""),
                    (
                        f'<span class="tableau__cellule-principale"><strong>{nom}</strong></span>',
                        "",
                    ),
                    (echapper(run.trigger_origin), "optionnelle"),
                    (badge(run.status), ""),
                    (nombre(run.volumes.read), "nombre"),
                    (nombre(run.volumes.valid), "optionnelle nombre"),
                    (nombre(run.volumes.rejected), "optionnelle nombre"),
                    (nombre(run.volumes.loaded), "nombre"),
                    (echapper(format_datetime(run.started_at)), "optionnelle"),
                ]
            )
        )
    return tableau(
        [
            ("Run", ""),
            ("Pipeline", ""),
            ("Origine", "optionnelle"),
            ("Statut", ""),
            ("Lues", "nombre"),
            ("Valides", "optionnelle nombre"),
            ("Rejetées", "optionnelle nombre"),
            ("Chargées", "nombre"),
            ("Début", "optionnelle"),
        ],
        lignes,
    )


def rendre_vue_ensemble(session: Session) -> str:
    """Écran d'accueil : indicateurs clés, débit, répartition et derniers runs."""
    runs = lister_runs(session, limit=5, status=None)
    recents = lister_runs(session, limit=24, status=None)
    nb_runs = _compteur(session, PipelineRun)
    par_statut = dict(
        session.execute(
            select(PipelineRun.status, func.count(PipelineRun.id)).group_by(PipelineRun.status)
        ).all()
    )
    nb_sources = _compteur(session, DataSource)
    nb_pipelines = _compteur(session, Pipeline)
    nb_fichiers = _compteur(session, ImportFile)
    nb_ventes = _compteur(session, Sale)

    reussis = int(par_statut.get("success", 0) or 0)
    echoues = int(par_statut.get("failed", 0) or 0)
    taux_succes = (reussis / nb_runs) if nb_runs else 0.0

    dernier = lister_runs(session, limit=1, status=None)
    taux_rejet: float | None = None
    dernier_id: int | None = None
    if dernier:
        dernier_id = dernier[0].id
        run_db = session.get(PipelineRun, dernier_id)
        rapport = (
            run_db.quality_report if run_db and isinstance(run_db.quality_report, dict) else {}
        )
        taux_rejet = float(rapport.get("rejection_rate", 0) or 0)
    lignes_lues_dernier = dernier[0].volumes.read if dernier else 0

    if taux_rejet is None or lignes_lues_dernier <= 0:
        note_rejet = (
            f'Aucune ligne analysée · <a href="/ui/runs/{dernier_id}">#{dernier_id}</a>'
            if dernier_id is not None
            else "aucun run analysé"
        )
        carte_rejet = kpi("Dernier taux de rejet", "—", note=note_rejet)
    else:
        pct_rejet = taux_rejet * 100
        variante_rejet = (
            "kpi--echec" if pct_rejet >= 10 else ("kpi--succes" if pct_rejet < 2 else "")
        )
        carte_rejet = kpi(
            "Dernier taux de rejet",
            _percent(taux_rejet),
            unite="%",
            compteur=pct_rejet,
            decimales=1,
            variante=variante_rejet,
            note=(
                f'Sur le run <a href="/ui/runs/{dernier_id}">#{dernier_id}</a> · '
                f"{nombre(dernier[0].volumes.rejected if dernier else 0)} lignes rejetées"
                if dernier_id is not None and dernier
                else ""
            ),
        )

    cartes = "".join(
        [
            kpi(
                "Runs suivis",
                nombre(nb_runs),
                compteur=nb_runs,
                variante="kpi--vedette",
                note=f"{reussis} réussi(s) · {echoues} en échec · toutes origines",
            ),
            kpi(
                "Taux de succès",
                _percent(taux_succes),
                unite="%",
                compteur=taux_succes * 100,
                decimales=1,
                note="part des runs terminés avec succès",
            ),
            kpi(
                "Ventes chargées",
                nombre(nb_ventes),
                compteur=nb_ventes,
                note="Tables métier <code>sales</code>, upsert idempotent",
            ),
            carte_rejet,
        ]
    )
    puces = "".join(
        [
            f'<a class="stat-puce" href="/ui/sources"><strong>{nombre(nb_sources)}</strong>'
            "Sources</a>",
            f'<a class="stat-puce" href="/ui/pipeline"><strong>{nombre(nb_pipelines)}</strong>'
            "Pipelines</a>",
            f'<a class="stat-puce" href="/ui/impact"><strong>{nombre(nb_fichiers)}</strong>'
            "Fichiers importés</a>",
        ]
    )

    if nb_runs:
        segments = []
        legende = []
        for statut in STATUTS_FILTRE:
            compte = int(par_statut.get(statut, 0) or 0)
            if not compte:
                continue
            part = compte / nb_runs * 100
            segments.append(
                f'<span class="repartition__segment {echapper(statut)}" '
                f'style="--valeur:{part:.2f}%"></span>'
            )
            legende.append(
                f'<a class="legende__item" href="/ui/runs?status={echapper(statut)}">'
                f'<span class="legende__point {echapper(statut)}" aria-hidden="true"></span>'
                f"{echapper(statut_libelle(statut))} <strong>{nombre(compte)}</strong></a>"
            )
        bloc_repartition = (
            '<div class="panneau" data-reveal>'
            '<div class="panneau__entete"><div>'
            '<p class="surtitre">Statuts</p><h2>Répartition des runs</h2></div>'
            f'<p class="panneau__meta">{nombre(nb_runs)} run(s) au total</p></div>'
            f'<div class="repartition" role="img" aria-label="Répartition des runs par statut">'
            f"{''.join(segments)}</div>"
            f'<div class="legende">{"".join(legende)}</div></div>'
        )
    else:
        bloc_repartition = (
            '<div class="panneau">'
            + etat_vide(
                "Aucun statut à répartir",
                "La répartition apparaîtra dès le premier run terminé.",
            )
            + "</div>"
        )

    bloc_debit = (
        '<section class="panneau" aria-labelledby="titre-debit" data-reveal>'
        '<div class="panneau__entete"><div>'
        '<p class="surtitre">Débit</p><h2 id="titre-debit">Lignes lues par run</h2></div>'
        f'<p class="panneau__meta">{min(len(recents), 24)} dernier(s) run(s)</p></div>'
        f"{graphique_debit(recents)}</section>"
    )

    contenu = (
        f'<div class="kpi-grille">{cartes}</div>'
        f'<div class="stats-secondaires">{puces}</div>'
        f'<div class="section" data-section-etape="0" style="display:grid;gap:1rem">'
        f"{bloc_debit}{bloc_repartition}</div>"
        '<section class="section" aria-labelledby="titre-derniers-runs">'
        '<div class="section__entete"><h2 id="titre-derniers-runs">Derniers runs</h2>'
        '<a class="btn btn--discret btn--sm" href="/ui/runs">Tout l\'historique →</a></div>'
        f"{_tableau_runs(runs)}</section>"
        '<div class="boutons" style="margin-top:1.5rem">'
        '<a class="btn btn--primaire" href="/ui/runs">Tout l\'historique</a>'
        '<a class="btn btn--secondaire" href="/ui/sources">Voir les sources</a>'
        '<a class="btn btn--secondaire" href="/ui/pipeline">Voir les pipelines</a>'
        "</div>"
    )
    return page(
        "Vue d'ensemble",
        contenu,
        actif="/ui",
        surtitre="Vue d'ensemble",
        sous_titre="Suivi synthétique de la collecte, du contrôle qualité et du chargement.",
    )


def rendre_sources(session: Session) -> str:
    """Écran 2 : sources déclarées et leurs pipelines."""
    sources = session.scalars(select(DataSource).order_by(DataSource.name)).all()
    nb_fichiers = _compteur(session, ImportFile)
    nb_runs_total = _compteur(session, PipelineRun)
    nb_actives = sum(1 for source in sources if source.is_active)
    cartes = "".join(
        [
            kpi(
                "Sources déclarées",
                nombre(len(sources)),
                compteur=len(sources),
                variante="kpi--vedette",
            ),
            kpi("Sources actives", nombre(nb_actives), compteur=nb_actives),
            kpi("Fichiers importés", nombre(nb_fichiers), compteur=nb_fichiers),
            kpi("Runs exécutés", nombre(nb_runs_total), compteur=nb_runs_total),
        ]
    )
    if not sources:
        contenu = (
            f'<div class="kpi-grille">{cartes}</div>'
            '<div class="section">'
            + etat_vide(
                "Aucune source déclarée.",
                r"Lancez <code>dataflow run</code> pour en créer une.",
                action='<a class="btn btn--primaire" href="/ui/pipeline">Voir le pipeline</a>',
            )
            + "</div>"
        )
        return page("Sources", contenu, actif="/ui/sources", surtitre="Sources")

    lignes = []
    for source in sources:
        pipelines = session.scalars(
            select(Pipeline).where(Pipeline.data_source_id == source.id).order_by(Pipeline.name)
        ).all()
        ids_pipelines = [pipeline.id for pipeline in pipelines]
        nb_runs = 0
        dernier: PipelineRun | None = None
        nb_fichiers_source = 0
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
            nb_fichiers_source = int(
                session.scalar(
                    select(func.count(ImportFile.id))
                    .join(PipelineRun, ImportFile.run_id == PipelineRun.id)
                    .where(PipelineRun.pipeline_id.in_(ids_pipelines))
                )
                or 0
            )
        noms_pipelines = ", ".join(echapper(pipeline.name) for pipeline in pipelines) or "—"
        etat = (
            f'<a class="lien-run" href="/ui/runs/{dernier.id}">#{dernier.id}</a> '
            f"{badge(dernier.status)}"
            if dernier is not None
            else "—"
        )
        actif = (
            '<span class="badge success">oui</span>'
            if source.is_active
            else '<span class="badge">non</span>'
        )
        lignes.append(
            cellules_ligne(
                [
                    (
                        '<span class="tableau__cellule-principale">'
                        f"<strong>{echapper(source.name)}</strong>"
                        f'<span class="tableau__sous-texte">{echapper(source.description or "—")}</span>'
                        "</span>",
                        "",
                    ),
                    (
                        f'<span class="badge badge--neutre">{echapper(source.source_type)}</span>',
                        "",
                    ),
                    (actif, "optionnelle"),
                    (noms_pipelines, ""),
                    (nombre(nb_runs), "nombre"),
                    (nombre(nb_fichiers_source), "optionnelle nombre"),
                    (etat, ""),
                ]
            )
        )
    table = tableau(
        [
            ("Source", ""),
            ("Type", ""),
            ("Active", "optionnelle"),
            ("Pipelines", ""),
            ("Runs", "nombre"),
            ("Fichiers", "optionnelle nombre"),
            ("Dernier run", ""),
        ],
        lignes,
    )
    contenu = (
        f'<div class="kpi-grille">{cartes}</div>'
        '<section class="section" aria-labelledby="titre-sources">'
        '<div class="section__entete"><h2 id="titre-sources">Sources et rattachements</h2>'
        f'<p class="panneau__meta">{nombre(len(sources))} source(s)</p></div>'
        f"{table}</section>"
    )
    return page(
        "Sources",
        contenu,
        actif="/ui/sources",
        surtitre="Sources",
        sous_titre="Sources déclarées (fichiers ou API) et volume de traitements associé.",
    )


def rendre_pipeline(session: Session) -> str:
    """Écran 3 : flux du pipeline, pipelines déclarés et règles qualité."""
    nb_fichiers = _compteur(session, ImportFile)
    nb_runs = _compteur(session, PipelineRun)
    nb_rejets = _compteur(session, RejectedRecord)
    nb_ventes = _compteur(session, Sale)

    flux = [
        (
            "01",
            "Import",
            "Contrôle du fichier, zone brute et empreinte SHA-256.",
            nombre(nb_fichiers),
            "fichiers importés",
        ),
        (
            "02",
            "Transformation",
            "Typage Pydantic, normalisation et règles Q1 à Q10.",
            nombre(nb_runs),
            "runs exécutés",
        ),
        (
            "03",
            "Contrôle qualité",
            f"{len(REGLES)} règles bloquantes ou avertissements, rejets motivés.",
            nombre(nb_rejets),
            "lignes rejetées",
        ),
        (
            "04",
            "Chargement",
            "Upsert idempotent par lot, SCD2 clients et produits.",
            nombre(nb_ventes),
            "ventes chargées",
        ),
    ]
    blocs_flux = "".join(
        f'<article class="flux__etape"><span class="flux__numero">{numero}</span>'
        f"<strong>{echapper(titre)}</strong><p>{echapper(texte)}</p>"
        f'<span class="flux__volume"><strong>{volume}</strong> {echapper(unite)}</span></article>'
        for numero, titre, texte, volume, unite in flux
    )
    bloc_flux = f'<div class="flux" aria-label="Étapes du pipeline">{blocs_flux}</div>'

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
            volumes = volumes_run(session, dernier)
            statut = (
                f'<a class="lien-run" href="/ui/runs/{dernier.id}">#{dernier.id}</a> '
                f"{badge(dernier.status)}"
            )
            volumes_texte = (
                f"{nombre(volumes.read)} lues / {nombre(volumes.valid)} valides / "
                f"{nombre(volumes.rejected)} rejetées / {nombre(volumes.loaded)} chargées"
            )
        else:
            statut, volumes_texte = "—", "—"
        lignes_pipelines.append(
            cellules_ligne(
                [
                    (
                        '<span class="tableau__cellule-principale">'
                        f"<strong>{echapper(pipeline.name)}</strong>"
                        f'<span class="tableau__sous-texte">{echapper(pipeline.description or "—")}</span>'
                        "</span>",
                        "",
                    ),
                    (echapper(nom_source or "—"), ""),
                    (statut, ""),
                    (echapper(volumes_texte), "optionnelle"),
                ]
            )
        )
    tableau_pipelines = (
        tableau(
            [
                ("Pipeline", ""),
                ("Source", ""),
                ("Dernier run", ""),
                ("Volumes", "optionnelle"),
            ],
            lignes_pipelines,
        )
        if lignes_pipelines
        else etat_vide(
            "Aucun pipeline déclaré.",
            "Créez un pipeline avec <code>dataflow run --pipeline &lt;nom&gt;</code>.",
        )
    )

    lignes_regles = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?rule={echapper(regle.code)}">{echapper(regle.code)}</a>',
                    "",
                ),
                (echapper(regle.libelle), ""),
                (
                    '<span class="badge failed">bloquante</span>'
                    if regle.bloquante
                    else '<span class="badge partial">avertissement</span>',
                    "",
                ),
            ]
        )
        for regle in REGLES
    ]
    tableau_regles = tableau(
        [("Code", ""), ("Règle", ""), ("Sévérité", "")],
        lignes_regles,
        classe="tableau--compact",
    )
    onglets_html = onglets(
        "pipeline",
        [
            (
                "pipelines",
                "Pipelines",
                str(len(lignes_pipelines)),
                f'<div class="panneau">{tableau_pipelines}</div>',
            ),
            (
                "regles",
                "Règles qualité",
                str(len(REGLES)),
                f'<div class="panneau">{tableau_regles}</div>',
            ),
        ],
        etiquette="Sections du pipeline",
    )
    contenu = bloc_flux + onglets_html
    return page(
        "Pipeline",
        contenu,
        actif="/ui/pipeline",
        surtitre="Pipeline",
        sous_titre="Étapes de traitement, pipelines rattachés aux sources et contrôles qualité.",
    )


def rendre_runs(session: Session, statut: str | None = None) -> str:
    """Écran 4 : historique des runs avec filtre de statut."""
    statut_valide = statut if statut in STATUTS_FILTRE else None
    runs = lister_runs(session, limit=100, status=statut_valide)  # type: ignore[arg-type]
    comptes = dict(
        session.execute(
            select(PipelineRun.status, func.count(PipelineRun.id)).group_by(PipelineRun.status)
        ).all()
    )
    total = sum(int(v or 0) for v in comptes.values())
    filtres = [
        '<a class="filtre'
        + (" actif" if statut_valide is None else "")
        + '" href="/ui/runs"'
        + (' aria-current="true"' if statut_valide is None else "")
        + f'>Tous <span class="compteur">{nombre(total)}</span></a>'
    ]
    for candidat in STATUTS_FILTRE:
        classe = "filtre actif" if statut_valide == candidat else "filtre"
        courant = ' aria-current="true"' if statut_valide == candidat else ""
        filtres.append(
            f'<a class="{classe}" href="/ui/runs?status={candidat}"{courant}>'
            f'{echapper(statut_libelle(candidat))} <span class="compteur">'
            f"{nombre(int(comptes.get(candidat, 0) or 0))}"
            "</span></a>"
        )
    if runs:
        corps = _tableau_runs(runs)
    elif statut_valide:
        corps = etat_vide(
            f"Aucun run « {statut_libelle(statut_valide)} »",
            "Aucun run ne correspond à ce filtre pour le moment.",
            action='<a class="btn btn--secondaire btn--sm" href="/ui/runs">Voir tous les runs</a>',
        )
    else:
        corps = _tableau_runs(runs)
    contenu = (
        f'<div class="filtres" role="navigation" aria-label="Filtrer par statut">{"".join(filtres)}</div>'
        f"{corps}"
    )
    return page(
        "Historique des runs",
        contenu,
        actif="/ui/runs",
        surtitre="Historique",
        sous_titre="100 runs les plus récents, avec statut et volumes par étape.",
    )
