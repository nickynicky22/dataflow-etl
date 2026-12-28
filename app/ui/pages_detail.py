"""Écran de détail d'un run : frise d'exécution, KPI, qualité, chargement, logs."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.runs import RunDetail, detail_run
from app.models import ImportFile, Sale
from app.ui.composants import (
    alerte,
    badge,
    cellules_ligne,
    etat_vide,
    jauge,
    kpi,
    meta_liste,
    nombre,
    tableau,
)
from app.ui.layout import page
from app.ui.theme import echapper, format_datetime, format_taux

ETAPES_FRISE: tuple[tuple[str, str, int, str], ...] = (
    ("Extraction", "resume", 0, "extraction"),
    ("Staging", "staging", 1, "staging"),
    ("Validation", "staging", 1, "validation"),
    ("Chargement", "chargement", 2, "chargement"),
    ("Export", "export", 3, "export"),
)


def _heure_log(valeur: Any) -> str:
    if not valeur:
        return "—"
    texte = str(valeur)
    try:
        instant = datetime.fromisoformat(texte.replace("Z", "+00:00"))
        return instant.strftime("%H:%M:%S")
    except ValueError:
        return texte[:19]


def _horodatage_logs(logs: list[dict[str, Any]], evenements: set[str]) -> str | None:
    for entree in logs:
        if entree.get("event") in evenements and entree.get("timestamp"):
            return _heure_log(entree["timestamp"])
    return None


def _duree(detail: RunDetail) -> str:
    if detail.started_at is None or detail.finished_at is None:
        return "—"
    secondes = max(0, int((detail.finished_at - detail.started_at).total_seconds()))
    if secondes < 60:
        return f"{secondes} s"
    minutes, reste = divmod(secondes, 60)
    return f"{minutes} min {reste:02d} s"


def _frise(detail: RunDetail, fichier: ImportFile | None) -> str:
    heure_fin = _heure_log(detail.finished_at.isoformat() if detail.finished_at else None)
    heure_extraction = (
        _heure_log(fichier.imported_at) if fichier is not None else _heure_log(detail.started_at)
    )
    heure_staging = _horodatage_logs(detail.logs, {"transform", "staging", "transforme"})
    heure_chargement = _horodatage_logs(detail.logs, {"load", "chargement", "charge"})
    details = (
        f"{heure_extraction} · {nombre(detail.volumes.read)} lues",
        f"{heure_staging or heure_fin} · {nombre(detail.volumes.valid)} stagées",
        f"{heure_staging or heure_fin} · {nombre(detail.volumes.rejected)} rejetées",
        f"{heure_chargement or heure_fin} · {nombre(detail.volumes.loaded)} chargées",
        f"{heure_fin} · rapports prêts",
    )
    unite = detail.status in ("success", "partial")
    etapes = []
    for index, (libelle, ancre, section, cle) in enumerate(ETAPES_FRISE):
        classes = "frise__etape"
        if unite or (detail.status == "failed" and cle in ("extraction", "staging", "validation")):
            classes += " est-faite"
        elif detail.status == "failed" and cle == "chargement":
            classes += " est-erreur"
        elif index == 0 and detail.status in ("pending", "running"):
            classes += " est-active"
        etapes.append(
            f'<li class="{classes}" data-section="{section}" data-cle="{cle}">'
            f'<a href="#{ancre}">'
            f'<span class="frise__libelle">{echapper(libelle)}</span>'
            f'<span class="frise__detail">{echapper(details[index])}</span>'
            "</a></li>"
        )
    return (
        '<nav class="frise" aria-label="Étapes d\'exécution du run" data-frise>'
        '<ol class="frise__liste">'
        '<li class="frise__ligne" aria-hidden="true">'
        '<span class="frise__progression"></span></li>'
        f"{''.join(etapes)}</ol></nav>"
    )


def _tableaux_qualite(detail: RunDetail) -> str:
    rapport = detail.quality_report or {}
    blocs: list[str] = []
    by_rule = rapport.get("by_rule") or {}
    if isinstance(by_rule, dict) and by_rule:
        lignes = []
        for code, valeurs in by_rule.items():
            if not isinstance(valeurs, dict):
                continue
            taux = float(valeurs.get("rate", 0) or 0)
            severite = str(valeurs.get("severity", ""))
            badge_sev = (
                '<span class="badge failed">bloquante</span>'
                if severite.lower().startswith("bloqu")
                else f'<span class="badge partial">{echapper(severite or "—")}</span>'
            )
            lignes.append(
                cellules_ligne(
                    [
                        (f"<strong>{echapper(code)}</strong>", ""),
                        (echapper(valeurs.get("label", "")), ""),
                        (badge_sev, "optionnelle"),
                        (nombre(int(valeurs.get("count", 0) or 0)), "nombre"),
                        (
                            '<div class="cellule-barre">'
                            + jauge(taux * 100, variante="echec", libelle=f"Taux de rejet {code}")
                            + f'<span class="nombre">{echapper(format_taux(taux))}</span></div>',
                            "nombre",
                        ),
                    ]
                )
            )
        blocs.append(
            '<div class="panneau"><div class="panneau__entete"><div>'
            '<p class="surtitre">Par règle</p><h3>Rejets par règle</h3></div>'
            f'<p class="panneau__meta">{len(by_rule)} règle(s) déclenchée(s)</p></div>'
            + tableau(
                [
                    ("Code", ""),
                    ("Règle", ""),
                    ("Sévérité", "optionnelle"),
                    ("Rejets", "nombre"),
                    ("Taux", "nombre"),
                ],
                lignes,
            )
            + "</div>"
        )
    by_field = rapport.get("by_field") or {}
    if isinstance(by_field, dict) and by_field:
        lignes_champs = []
        for champ, valeurs in sorted(by_field.items()):
            if not isinstance(valeurs, dict):
                continue
            taux = float(valeurs.get("rate", 0) or 0)
            lignes_champs.append(
                cellules_ligne(
                    [
                        (f"<code>{echapper(valeurs.get('field', champ))}</code>", ""),
                        (nombre(int(valeurs.get("count", 0) or 0)), "nombre"),
                        (
                            '<div class="cellule-barre">'
                            + jauge(taux * 100, variante="echec", libelle=f"Taux {champ}")
                            + f'<span class="nombre">{echapper(format_taux(taux))}</span></div>',
                            "nombre",
                        ),
                    ]
                )
            )
        blocs.append(
            '<div class="panneau"><div class="panneau__entete"><div>'
            '<p class="surtitre">Par champ</p><h3>Rejets par champ</h3></div>'
            f'<p class="panneau__meta">{len(by_field)} champ(s)</p></div>'
            + tableau(
                [("Champ", ""), ("Rejets", "nombre"), ("Taux", "nombre")],
                lignes_champs,
                classe="tableau--compact",
            )
            + "</div>"
        )
    if not blocs:
        return etat_vide(
            "Aucun rapport qualité enregistré pour ce run.",
            "La qualité sera calculée au prochain passage de la transformation.",
        )
    return "".join(blocs)


def rendre_detail_run(session: Session, run_id: int) -> str | None:
    """Écran 5 : détail d'un run (volumes, qualité, chargement, logs, lignée)."""
    try:
        detail = detail_run(run_id, session)
    except HTTPException:
        return None

    lire = detail.volumes.read
    rejet_pct = (detail.volumes.rejected / lire * 100) if lire else 0.0
    valide_pct = (detail.volumes.valid / lire * 100) if lire else 0.0
    charge_pct = (detail.volumes.loaded / lire * 100) if lire else 0.0

    cartes = "".join(
        [
            kpi(
                "Lues",
                nombre(detail.volumes.read),
                compteur=detail.volumes.read,
                variante="kpi--vedette",
                note="lignes extraites du fichier source",
                jauge_pct=100,
                jauge_libelle="Toutes les lignes lues",
            ),
            kpi(
                "Valides",
                nombre(detail.volumes.valid),
                compteur=detail.volumes.valid,
                note=f"{valide_pct:.1f} % des lignes lues".replace(".", ","),
                jauge_pct=valide_pct,
                jauge_variante="succes",
                jauge_libelle="Part des lignes valides",
            ),
            kpi(
                "Rejetées",
                nombre(detail.volumes.rejected),
                compteur=detail.volumes.rejected,
                variante="kpi--echec" if detail.volumes.rejected else "",
                note=f"{rejet_pct:.1f} % des lignes lues".replace(".", ","),
                jauge_pct=rejet_pct,
                jauge_variante="echec",
                jauge_libelle="Part des lignes rejetées",
            ),
            kpi(
                "Chargées",
                nombre(detail.volumes.loaded),
                compteur=detail.volumes.loaded,
                note=f"{charge_pct:.1f} % des lignes lues".replace(".", ","),
                jauge_pct=charge_pct,
                jauge_libelle="Part des lignes chargées",
            ),
        ]
    )

    meta = meta_liste(
        [
            ("Pipeline", echapper(detail.pipeline_name or "—")),
            ("Origine", echapper(detail.trigger_origin)),
            ("Statut", badge(detail.status)),
            ("Début", echapper(format_datetime(detail.started_at))),
            ("Fin", echapper(format_datetime(detail.finished_at))),
            ("Durée", echapper(_duree(detail))),
            (
                "Corrélation",
                f"<code>{echapper(detail.correlation_id or '—')}</code>",
            ),
        ]
    )
    bloc_erreur = (
        alerte(
            "erreur",
            "Le run s'est arrêté avec une erreur",
            echapper(detail.error_message),
            role="alert",
        )
        if detail.error_message
        else ""
    )

    qualite = detail.quality_report or {}
    taux_global = float(qualite.get("rejection_rate", 0) or 0)
    avertissements = int(qualite.get("warnings_count", 0) or 0)
    lots_echec = len(detail.failed_batches)
    if detail.quality_report:
        resume_qualite = (
            '<div class="panneau panneau--accent"><div class="panneau__entete"><div>'
            '<p class="surtitre">Validation</p><h3>Synthèse qualité</h3></div>'
            f'<p class="panneau__meta">{echapper(format_taux(taux_global))} de rejet</p></div>'
            f"<p>Taux de rejet global : <strong>{echapper(format_taux(taux_global))}</strong> "
            f"— avertissements : <strong>{avertissements}</strong> "
            f"— lots en échec : <strong>{lots_echec}</strong></p>"
            '<div style="margin-top:0.8rem">'
            + jauge(taux_global * 100, variante="echec", libelle="Taux de rejet global")
            + "</div></div>"
        )
    else:
        resume_qualite = ""
    tableaux_qualite = _tableaux_qualite(detail)

    chargement = detail.load_report or {}
    if chargement:
        lignes_chargement = [
            cellules_ligne(
                [
                    (f"<code>{echapper(cle)}</code>", ""),
                    (
                        echapper(valeur)
                        if not isinstance(valeur, bool)
                        else ("oui" if valeur else "non"),
                        "nombre",
                    ),
                ]
            )
            for cle, valeur in chargement.items()
            if not isinstance(valeur, (dict, list))
        ]
        bloc_chargement = tableau([("Indicateur", ""), ("Valeur", "nombre")], lignes_chargement)
    else:
        bloc_chargement = etat_vide(
            "Aucun rapport de chargement.",
            "Le chargement n'a pas encore été exécuté pour ce run.",
        )

    if detail.failed_batches:
        lots = "".join(
            f'<li><span class="mono">{echapper(lot)}</span></li>' for lot in detail.failed_batches
        )
        bloc_lots = alerte(
            "erreur",
            f"Lots en échec ({lots_echec})",
            f'<ul class="liste-simple">{lots}</ul>',
            role="alert",
        )
    else:
        bloc_lots = ""

    logs = []
    for entree in detail.logs:
        niveau = str(entree.get("level", "info") or "info").lower()
        horodatage = str(entree.get("timestamp", "") or "")
        logs.append(
            "<li>"
            f'<span class="logs__heure" title="{echapper(horodatage)}">'
            f"{echapper(_heure_log(horodatage))}</span>"
            f'<span class="logs__niveau logs__niveau--{echapper(niveau)}">'
            f"{echapper(niveau)}</span>"
            '<div class="logs__message">'
            f'<span class="logs__event">{echapper(entree.get("event", ""))}</span>'
            f"{echapper(entree.get('message', ''))}</div></li>"
        )
    bloc_logs = (
        '<div class="panneau">' + f'<ul class="logs">{"".join(logs)}</ul>' + "</div>"
        if logs
        else etat_vide("Aucun log pour ce run.", "Le journal apparaîtra pendant l'exécution.")
    )

    fichier = session.scalar(
        select(ImportFile).where(ImportFile.run_id == detail.id).order_by(ImportFile.id)
    )
    ventes = session.scalars(
        select(Sale).where(Sale.run_id == detail.id).order_by(Sale.id).limit(10)
    ).all()
    lien_impact = (
        f'<a class="btn btn--secondaire" href="/ui/impact?file_id={fichier.id}">'
        "Vue d'impact du fichier</a>"
        if fichier is not None
        else ""
    )
    liens_parcours = "".join(
        "<li>"
        f'<a href="/ui/sales/{quote(vente.business_key, safe="")}/lineage">'
        f'<span class="mono">{echapper(vente.business_key)}</span>'
        f"<span>{echapper(vente.amount)} {echapper(vente.currency)}</span></a>"
        "</li>"
        for vente in ventes
    )
    bloc_parcours = (
        "<h3>Lignée visuelle d'une donnée</h3>"
        '<p class="petit-texte" style="margin:0.3rem 0 0.8rem">'
        "Choisissez une vente pour suivre son parcours complet : "
        "fichier source → brut → validation → vente → versions SCD2.</p>"
        f'<ul class="lignee-liste">{liens_parcours}</ul>'
        if liens_parcours
        else ""
    )

    bloc_parcours_html = (
        f'<div class="panneau" style="margin-top:1rem">{bloc_parcours}</div>'
        if bloc_parcours
        else ""
    )

    boutons = (
        '<div class="boutons">'
        f'<a class="btn btn--primaire" href="/api/v1/runs/{detail.id}/report.pdf">'
        "Rapport qualité (PDF)</a>"
        f'<a class="btn btn--secondaire" href="/api/v1/runs/{detail.id}/report.html">'
        "Rapport qualité (HTML)</a>"
        f'<a class="btn btn--secondaire" href="/api/v1/runs/{detail.id}/errors.csv">'
        "Erreurs (CSV)</a>"
        f"{lien_impact}"
        '<a class="btn btn--discret" href="/ui/runs">Retour à l\'historique</a>'
        "</div>"
    )

    contenu = (
        _frise(detail, fichier) + '<section class="section section--premiere" id="resume" '
        'data-section-etape="extraction" aria-labelledby="titre-resume">'
        '<div class="section__entete"><h2 id="titre-resume">Résumé de l\'exécution</h2>'
        f'<p class="panneau__meta">run #{detail.id} · pipeline '
        f"{echapper(detail.pipeline_name or '—')}</p></div>"
        f'<div class="panneau">{meta}</div>'
        f"{bloc_erreur}"
        f'<div class="kpi-grille" style="margin-top:1rem">{cartes}</div>'
        "</section>"
        '<section class="section" id="staging" data-section-etape="staging" '
        'aria-labelledby="titre-qualite">'
        '<div class="section__entete"><h2 id="titre-qualite">Qualité</h2>'
        '<a class="btn btn--discret btn--sm" href="/ui/impact?rule=Q4">Vue d\'impact →</a></div>'
        f'<div class="pile">{resume_qualite}{tableaux_qualite}</div>'
        "</section>"
        '<section class="section" id="chargement" data-section-etape="chargement" '
        'aria-labelledby="titre-chargement">'
        '<div class="section__entete"><h2 id="titre-chargement">Chargement</h2>'
        '<p class="panneau__meta">upsert idempotent par lot · SCD2</p></div>'
        f"{bloc_lots}{bloc_chargement}"
        "</section>"
        '<section class="section" id="export" data-section-etape="export" '
        'aria-labelledby="titre-export">'
        '<div class="section__entete"><h2 id="titre-export">Exports et journal</h2>'
        '<p class="panneau__meta">rapports, lignée et logs du run</p></div>'
        f"{boutons}"
        f"{bloc_parcours_html}"
        f'<h3 style="margin-top:1.5rem">Logs du run ({len(detail.logs)})</h3>'
        f'<div style="margin-top:0.6rem">{bloc_logs}</div>'
        "</section>"
    )
    return page(
        f"Run #{detail.id}",
        contenu,
        actif="/ui/runs",
        surtitre="Détail du run",
        sous_titre="Détail complet : volumes, indicateurs qualité, chargement et journal.",
        actions=(
            f'<a class="btn btn--secondaire btn--sm" href="/ui/runs">← Historique</a>'
            f'<a class="btn btn--primaire btn--sm" href="/api/v1/runs/{detail.id}/report.pdf">'
            "Rapport qualité</a>"
        ),
    )
