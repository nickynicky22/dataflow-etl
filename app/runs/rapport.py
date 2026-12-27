"""Rapport qualité exportable en HTML autonome (semaine 5).

Reprend les indicateurs du run (volumes, qualité par règle et par champ,
avertissements, rapport de chargement), les logs et la lignée simple des ventes
chargées par le run (vente → ligne stagée → brut → run → fichier source).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Pipeline, PipelineRun, Sale
from app.runs.lignee import lignee_vente
from app.runs.suivi import logs_synthetiques, volumes_run
from app.ui.theme import CSS_BASE, badge_statut, echapper, format_datetime, format_taux

MAX_LIGNEES_LIGNEE = 25


def _tableau_par_regle(rapport: dict[str, Any]) -> str:
    by_rule = rapport.get("by_rule") or {}
    if not isinstance(by_rule, dict) or not by_rule:
        return '<p class="vide">Aucun rejet par règle.</p>'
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
    return (
        "<table><thead><tr><th>Code</th><th>Règle</th><th>Sévérité</th>"
        '<th class="nombre">Rejets</th><th class="nombre">Taux</th></tr></thead>'
        f"<tbody>{''.join(lignes)}</tbody></table>"
    )


def _tableau_par_champ(rapport: dict[str, Any]) -> str:
    by_field = rapport.get("by_field") or {}
    if not isinstance(by_field, dict) or not by_field:
        return '<p class="vide">Aucun rejet par champ.</p>'
    lignes = "".join(
        "<tr>"
        f"<td>{echapper(valeurs.get('field', champ))}</td>"
        f'<td class="nombre">{valeurs.get("count", 0)}</td>'
        f'<td class="nombre">{format_taux(float(valeurs.get("rate", 0)))}</td>'
        "</tr>"
        for champ, valeurs in sorted(by_field.items())
        if isinstance(valeurs, dict)
    )
    return (
        "<table><thead><tr><th>Champ</th>"
        '<th class="nombre">Rejets</th><th class="nombre">Taux</th></tr></thead>'
        f"<tbody>{lignes}</tbody></table>"
    )


def _tableau_lignee(session: Session, run_id: int) -> str:
    ventes = session.scalars(
        select(Sale).where(Sale.run_id == run_id).order_by(Sale.id).limit(MAX_LIGNEES_LIGNEE)
    ).all()
    if not ventes:
        return '<p class="vide">Aucune vente chargée par ce run.</p>'
    lignes = []
    for vente in ventes:
        lignee = lignee_vente(session, vente.business_key) or {}
        stage = lignee.get("staged_record") or {}
        brut = lignee.get("raw_record") or {}
        fichier = lignee.get("source_file") or {}
        lignes.append(
            "<tr>"
            f"<td><code>{echapper(vente.business_key)}</code></td>"
            f'<td class="nombre">{echapper(vente.amount)} {echapper(vente.currency)}</td>'
            f"<td>#{echapper(stage.get('id', '—'))} (ligne {echapper(stage.get('row_number', '—'))})</td>"
            f"<td>#{echapper(brut.get('id', '—'))} "
            f"<code>{echapper(str(brut.get('row_checksum', '—'))[:12])}</code></td>"
            f"<td>{echapper(fichier.get('filename', '—'))} "
            f"<code>{echapper(str(fichier.get('checksum_sha256', '—'))[:12])}</code></td>"
            "</tr>"
        )
    note = ""
    total = int(
        session.scalar(
            select(Sale.id).where(Sale.run_id == run_id).order_by(Sale.id.desc()).limit(1)
        )
        or 0
    )
    if len(ventes) >= MAX_LIGNEES_LIGNEE:
        note = (
            f'<p class="vide">Lignée limitée aux {MAX_LIGNEES_LIGNEE} premières ventes du run '
            f"(dernier id de vente : {total}).</p>"
        )
    return (
        '<table><thead><tr><th>Vente (clé métier)</th><th class="nombre">Montant</th>'
        "<th>Ligne stagée</th><th>Enregistrement brut</th><th>Fichier source</th></tr></thead>"
        f"<tbody>{''.join(lignes)}</tbody></table>{note}"
    )


def generer_rapport_html(session: Session, run_id: int) -> str | None:
    """Génère le rapport HTML autonome d'un run, ou None si le run est absent."""
    run = session.get(PipelineRun, run_id)
    if run is None:
        return None
    pipeline = session.get(Pipeline, run.pipeline_id)
    volumes = volumes_run(session, run)
    rapport = run.quality_report if isinstance(run.quality_report, dict) else {}
    chargement = run.load_report if isinstance(run.load_report, dict) else {}
    logs = logs_synthetiques(run)
    entetes_lots = chargement.get("failed_batches") or []
    lignes_chargement = "".join(
        f"<tr><td>{echapper(cle)}</td><td>{echapper(valeur)}</td></tr>"
        for cle, valeur in chargement.items()
        if not isinstance(valeur, (dict, list))
    )
    logs_html = "".join(
        "<li>"
        f'<div class="meta">{echapper(entree.get("timestamp", ""))} · '
        f"{echapper(entree.get('event', ''))} · {echapper(entree.get('level', ''))}</div>"
        f"{echapper(entree.get('message', ''))}"
        "</li>"
        for entree in logs
    )
    cartes = "".join(
        f'<div class="carte"><div class="valeur">{valeur}</div>'
        f'<div class="libelle">{echapper(libelle)}</div></div>'
        for libelle, valeur in (
            ("Lues", volumes.read),
            ("Valides", volumes.valid),
            ("Rejetées", volumes.rejected),
            ("Chargées", volumes.loaded),
        )
    )
    contenu = (
        "<h1>Rapport qualité — Run "
        f"#{run.id}</h1>"
        f'<p class="sous-titre">Pipeline : <strong>{echapper(pipeline.name if pipeline else "—")}</strong> · '
        f"Statut : {badge_statut(run.status)} · "
        f"Corrélation : <code>{echapper(run.correlation_id or '—')}</code></p>"
        '<div class="panneau">'
        f"<p><strong>Début :</strong> {echapper(format_datetime(run.started_at))} · "
        f"<strong>Fin :</strong> {echapper(format_datetime(run.finished_at))}</p>"
        f"{'<p><strong>Erreur :</strong> ' + echapper(run.error_message) + '</p>' if run.error_message else ''}"
        "</div>"
        f'<div class="cartes">{cartes}</div>'
        "<h2>Indicateurs qualité</h2>"
        '<div class="panneau">'
        f"<p>Taux de rejet global : <strong>{format_taux(float(rapport.get('rejection_rate', 0)))}</strong> · "
        f"avertissements : <strong>{rapport.get('warnings_count', 0)}</strong> · "
        f"lots en échec : <strong>{len(entetes_lots) if isinstance(entetes_lots, list) else 0}</strong></p>"
        "</div>"
        f'<div class="panneau">{_tableau_par_regle(rapport)}</div>'
        f'<div class="panneau">{_tableau_par_champ(rapport)}</div>'
        "<h2>Chargement</h2>"
        '<div class="panneau">'
        + (
            "<table><thead><tr><th>Indicateur</th><th>Valeur</th></tr></thead>"
            f"<tbody>{lignes_chargement}</tbody></table>"
            if lignes_chargement
            else '<p class="vide">Aucun rapport de chargement.</p>'
        )
        + "</div>"
        "<h2>Lignée simple des ventes chargées</h2>"
        f'<div class="panneau">{_tableau_lignee(session, run.id)}</div>'
        f"<h2>Logs du run ({len(logs)})</h2>"
        f'<div class="panneau"><ul class="logs">{logs_html}</ul></div>'
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>Rapport qualité run {run.id} — DataFlow ETL</title>\n"
        f"<style>{CSS_BASE}</style>\n"
        "</head>\n<body>\n"
        f"<main>{contenu}</main>\n"
        "</body>\n</html>\n"
    )
