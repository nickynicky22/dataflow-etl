"""CLI ``dataflow`` : run, validation, historique, export et administration."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.contracts import ContractError, charger_contrat, detecter_derive_fichier
from app.db.session import get_session_factory
from app.exports import ExportError, exporter_stockmind
from app.extractors import FileImportError
from app.logging_config import (
    configurer_logs,
    reset_correlation_id,
    set_correlation_id,
)
from app.models import Pipeline, PipelineRun
from app.retention import purger_retention
from app.runs import volumes_run
from app.runs.execution import RunDejaEnCoursError, RunExecutionError, executer_run_complet
from app.runs.rapport_pdf import generer_rapport_pdf
from app.security import (
    ROLES,
    AuthError,
    changer_mot_de_passe,
    creer_utilisateur,
    desactiver_utilisateur,
    lister_utilisateurs,
)
from app.transform.validation import valider_fichier

STATUTS = ("pending", "running", "success", "partial", "failed")


def _construire_parseur() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        prog="dataflow",
        description="DataFlow ETL — exécution, validation et historique des runs.",
    )
    parseur.add_argument("--log-level", default="WARNING", help="Niveau des logs JSON (stderr).")
    sous = parseur.add_subparsers(dest="commande", required=True)

    cmd_run = sous.add_parser("run", help="Importer, transformer et charger un fichier.")
    cmd_run.add_argument("fichier", help="Chemin du fichier CSV ou XLSX.")
    cmd_run.add_argument("--pipeline", default="cli-pipeline", help="Nom du pipeline.")
    cmd_run.add_argument("--source", default="cli-source", help="Nom de la source.")
    cmd_run.add_argument(
        "--full",
        "--force",
        dest="full",
        action="store_true",
        help="Forcer le retraitement complet des lignes stagées (alias --force).",
    )
    cmd_run.add_argument(
        "--batch-size", type=int, default=5000, help="Taille des lots de chargement."
    )
    cmd_run.add_argument(
        "--correlation-id", default=None, help="Corrélation id (généré si absent)."
    )

    cmd_validate = sous.add_parser(
        "validate", help="Valider un fichier avec les règles qualité, sans base."
    )
    cmd_validate.add_argument("fichier", help="Chemin du fichier CSV ou XLSX.")

    cmd_history = sous.add_parser("history", help="Afficher l'historique des runs.")
    cmd_history.add_argument("--limit", type=int, default=20, help="Nombre de runs.")
    cmd_history.add_argument("--status", choices=STATUTS, default=None, help="Filtrer par statut.")
    cmd_history.add_argument("--json", action="store_true", help="Sortie JSON.")

    cmd_contract = sous.add_parser(
        "contract", help="Détecter la dérive d'un fichier par rapport à un contrat."
    )
    cmd_contract.add_argument(
        "contrat", help="Nom d'entité (ventes, clients, produits) ou chemin du contrat."
    )
    cmd_contract.add_argument("fichier", help="Chemin du fichier CSV ou XLSX reçu.")
    cmd_contract.add_argument("--json", action="store_true", help="Sortie JSON.")

    cmd_report = sous.add_parser("report", help="Exporter le rapport qualité d'un run en PDF.")
    cmd_report.add_argument("run_id", type=int, help="Identifiant du run.")
    cmd_report.add_argument(
        "--output",
        default=None,
        help="Fichier PDF de sortie (défaut : rapport_qualite_run_<id>.pdf).",
    )

    cmd_export = sous.add_parser(
        "export-stockmind",
        help="Exporter produits, clients, ventes et synthèse pour StockMind-AI.",
    )
    cmd_export.add_argument("run_id", type=int, help="Run réussi qui date l'export.")
    cmd_export.add_argument(
        "--output-dir",
        default=None,
        help="Dossier racine de l'export (défaut : exports/stockmind).",
    )

    cmd_retention = sous.add_parser(
        "retention", help="Appliquer la rétention des données anciennes."
    )
    cmd_retention.add_argument(
        "--dry-run",
        action="store_true",
        help="Afficher ce qui serait supprimé, sans rien supprimer.",
    )
    cmd_retention.add_argument("--json", action="store_true", help="Sortie JSON.")

    cmd_user = sous.add_parser("user", help="Gérer les comptes et rôles (reader, operator, admin).")
    user_sub = cmd_user.add_subparsers(dest="action_user", required=True)
    user_create = user_sub.add_parser("create", help="Créer un compte.")
    user_create.add_argument("username", help="Nom d'utilisateur.")
    user_create.add_argument("--role", choices=ROLES, default="reader", help="Rôle du compte.")
    user_create.add_argument("--password", default=None, help="Mot de passe (demandé si absent).")
    user_sub.add_parser("list", help="Lister les comptes.")
    user_disable = user_sub.add_parser("disable", help="Désactiver un compte.")
    user_disable.add_argument("username", help="Nom d'utilisateur.")
    user_password = user_sub.add_parser("set-password", help="Changer le mot de passe d'un compte.")
    user_password.add_argument("username", help="Nom d'utilisateur.")
    user_password.add_argument(
        "--password", default=None, help="Nouveau mot de passe (demandé si absent)."
    )
    return parseur


def _imprimer_json(charge: dict[str, Any]) -> None:
    print(json.dumps(charge, ensure_ascii=False, indent=2, default=str))


def commande_run(args: argparse.Namespace) -> int:
    """Exécute le pipeline complet sur un fichier et affiche le bilan."""
    fichier = Path(args.fichier)
    if not fichier.exists():
        print(f"Erreur : fichier introuvable : {fichier}", file=sys.stderr)
        return 1
    session = get_session_factory()()
    try:
        resultat = executer_run_complet(
            session,
            fichier,
            pipeline_nom=args.pipeline,
            source_nom=args.source,
            origine="cli",
            correlation_id=args.correlation_id or uuid.uuid4().hex,
            force_reprocess=bool(args.full),
            batch_size=args.batch_size,
        )
        _imprimer_json(resultat.to_dict())
        return 0 if resultat.status == "success" else 1
    except RunDejaEnCoursError as exc:
        print(f"Refusé : {exc}", file=sys.stderr)
        return 1
    except (FileImportError, RunExecutionError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def commande_validate(args: argparse.Namespace) -> int:
    """Valide un fichier sans écrire en base."""
    jeton = set_correlation_id(uuid.uuid4().hex)
    try:
        try:
            resultat = valider_fichier(args.fichier)
        except FileImportError as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 1
        _imprimer_json(resultat.to_dict())
        return 0
    finally:
        reset_correlation_id(jeton)


def commande_history(args: argparse.Namespace) -> int:
    """Liste les runs existants (tableau lisible ou JSON)."""
    session = get_session_factory()()
    try:
        requete = (
            select(PipelineRun, Pipeline.name)
            .join(Pipeline, PipelineRun.pipeline_id == Pipeline.id)
            .order_by(PipelineRun.id.desc())
            .limit(max(args.limit, 1))
        )
        if args.status is not None:
            requete = requete.where(PipelineRun.status == args.status)
        lignes = session.execute(requete).all()
        entrees: list[dict[str, Any]] = []
        for run, nom_pipeline in lignes:
            volumes = volumes_run(session, run)
            entrees.append(
                {
                    "id": run.id,
                    "pipeline": nom_pipeline,
                    "status": run.status,
                    "rows_read": volumes.read,
                    "rows_valid": volumes.valid,
                    "rows_rejected": volumes.rejected,
                    "rows_loaded": volumes.loaded,
                    "started_at": run.started_at.isoformat() if run.started_at else None,
                    "finished_at": run.finished_at.isoformat() if run.finished_at else None,
                    "correlation_id": run.correlation_id,
                }
            )
        if args.json:
            _imprimer_json({"runs": entrees})
            return 0
        if not entrees:
            print("Aucun run enregistré.")
            return 0
        entete = (
            f"{'ID':>5}  {'PIPELINE':<24}  {'STATUT':<9}  "
            f"{'LUES':>6}  {'VALIDES':>7}  {'REJETEES':>8}  {'CHARGEES':>8}  CORRELATION"
        )
        print(entete)
        for entree in entrees:
            print(
                f"{entree['id']:>5}  {str(entree['pipeline'])[:24]:<24}  "
                f"{entree['status']:<9}  {entree['rows_read']:>6}  "
                f"{entree['rows_valid']:>7}  {entree['rows_rejected']:>8}  "
                f"{entree['rows_loaded']:>8}  {entree['correlation_id'] or '-'}"
            )
        return 0
    except SQLAlchemyError as exc:
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def commande_contract(args: argparse.Namespace) -> int:
    """Détecte la dérive entre un contrat versionné et un fichier reçu."""
    jeton = set_correlation_id(uuid.uuid4().hex)
    try:
        try:
            contrat = charger_contrat(args.contrat)
            rapport = detecter_derive_fichier(contrat, args.fichier)
        except (ContractError, FileImportError) as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            return 1
        if args.json:
            _imprimer_json(rapport.to_dict())
        else:
            print(rapport.to_text())
        return 1 if rapport.en_derive else 0
    finally:
        reset_correlation_id(jeton)


def commande_export_stockmind(args: argparse.Namespace) -> int:
    """Écrit l'export StockMind-AI d'un run réussi et affiche son bilan."""
    session = get_session_factory()()
    try:
        rapport = exporter_stockmind(
            session,
            args.run_id,
            racine=Path(args.output_dir) if args.output_dir else None,
        )
        _imprimer_json(rapport.to_dict())
        return 0
    except ExportError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Erreur d'écriture de l'export : {exc}", file=sys.stderr)
        return 1
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def commande_report(args: argparse.Namespace) -> int:
    """Génère le rapport PDF d'un run et écrit le fichier demandé."""
    session = get_session_factory()()
    try:
        contenu = generer_rapport_pdf(session, args.run_id)
        if contenu is None:
            print(f"Erreur : run introuvable : {args.run_id}", file=sys.stderr)
            return 1
        destination = Path(args.output or f"rapport_qualite_run_{args.run_id}.pdf")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(contenu)
        _imprimer_json(
            {
                "run_id": args.run_id,
                "chemin": str(destination.resolve()),
                "taille_octets": len(contenu),
            }
        )
        return 0
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def commande_retention(args: argparse.Namespace) -> int:
    """Applique (ou simule) la purge des données trop anciennes."""
    settings = get_settings()
    session = get_session_factory()()
    try:
        rapport = purger_retention(
            session,
            jours_fichiers=settings.retention_import_files_days,
            jours_lignes_brutes=settings.retention_raw_records_days,
            jours_runs=settings.retention_runs_days,
            appliquer=not bool(args.dry_run),
        )
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()
    donnees = rapport.to_dict()
    if args.json:
        _imprimer_json(donnees)
        return 0
    action = "simulation" if args.dry_run else "appliquée"
    print(
        f"Rétention {action} (seuils : fichiers {rapport.seuil_fichiers.date()}, "
        f"lignes brutes {rapport.seuil_lignes_brutes.date()}, "
        f"runs {rapport.seuil_runs.date()})"
    )
    print(
        f"Runs supprimés : {rapport.runs_supprimes} "
        f"(gardés pour lignée : {rapport.runs_gardes_pour_lignee})"
    )
    print(
        f"Fichiers supprimés : {rapport.fichiers_supprimes} "
        f"(gardés pour lignée : {rapport.fichiers_gardes_pour_lignee})"
    )
    print(f"Lignes brutes supprimées : {rapport.lignes_brutes_supprimees}")
    return 0


def _mot_de_passe_depuis_args(args: argparse.Namespace) -> str:
    """Lit le mot de passe dans --password ou le demande sans écho."""
    valeur = args.password
    if valeur:
        return str(valeur)
    premier = getpass.getpass("Mot de passe : ")
    second = getpass.getpass("Confirmer le mot de passe : ")
    if premier != second:
        raise AuthError("Les deux saisies du mot de passe diffèrent")
    return premier


def commande_user(args: argparse.Namespace) -> int:
    """Crée, liste, désactive un compte ou change son mot de passe."""
    session = get_session_factory()()
    try:
        if args.action_user == "create":
            try:
                mot_de_passe = _mot_de_passe_depuis_args(args)
                compte = creer_utilisateur(session, args.username, mot_de_passe, role=args.role)
            except AuthError as exc:
                print(f"Erreur : {exc}", file=sys.stderr)
                return 1
            _imprimer_json(
                {
                    "username": compte.username,
                    "role": compte.role,
                    "status": "created",
                }
            )
            return 0
        if args.action_user == "list":
            comptes = lister_utilisateurs(session)
            if not comptes:
                print("Aucun compte enregistré.")
                return 0
            print(f"{'UTILISATEUR':<24}  {'ROLE':<8}  {'ACTIF':<5}  CREATION")
            for compte in comptes:
                cree = compte.created_at.isoformat() if compte.created_at else "-"
                actif = "oui" if compte.is_active else "non"
                print(f"{compte.username[:24]:<24}  {compte.role:<8}  {actif:<5}  {cree}")
            return 0
        if args.action_user == "disable":
            try:
                compte = desactiver_utilisateur(session, args.username)
            except AuthError as exc:
                print(f"Erreur : {exc}", file=sys.stderr)
                return 1
            _imprimer_json({"username": compte.username, "status": "disabled"})
            return 0
        if args.action_user == "set-password":
            try:
                mot_de_passe = _mot_de_passe_depuis_args(args)
                compte = changer_mot_de_passe(session, args.username, mot_de_passe)
            except AuthError as exc:
                print(f"Erreur : {exc}", file=sys.stderr)
                return 1
            _imprimer_json({"username": compte.username, "status": "password_updated"})
            return 0
        print(f"Action inconnue : {args.action_user}", file=sys.stderr)
        return 2
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Erreur base de données : {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Point d'entrée de la commande ``dataflow``."""
    parseur = _construire_parseur()
    args = parseur.parse_args(list(argv) if argv is not None else None)
    configurer_logs(str(args.log_level), stream=sys.stderr)
    if args.commande == "run":
        return commande_run(args)
    if args.commande == "validate":
        return commande_validate(args)
    if args.commande == "history":
        return commande_history(args)
    if args.commande == "contract":
        return commande_contract(args)
    if args.commande == "report":
        return commande_report(args)
    if args.commande == "export-stockmind":
        return commande_export_stockmind(args)
    if args.commande == "retention":
        return commande_retention(args)
    if args.commande == "user":
        return commande_user(args)
    print(f"Commande inconnue : {args.commande}", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
