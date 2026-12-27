"""Restauration PostgreSQL (pg_restore) d'une sauvegarde DataFlow ETL.

Usage :
    python scripts/restore_db.py backups/dataflow_etl_20261227_120000.dump
    python scripts/restore_db.py sauvegarde.dump --url postgresql+psycopg://user:mdp@hote:5432/base_cible

La base cible doit exister (par défaut celle de DATAFLOW_DATABASE_URL). Par
défaut, les tables existantes sont supprimées puis recréées (--clean --if-exists).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from app.sauvegarde import (  # noqa: E402
    SauvegardeError,
    parametres_connexion,
    restaurer,
    verifier_sauvegarde,
)


def main() -> int:
    parseur = argparse.ArgumentParser(description="Restauration pg_restore de DataFlow ETL.")
    parseur.add_argument("sauvegarde", help="Chemin du fichier .dump.")
    parseur.add_argument(
        "--url",
        default=None,
        help="URL SQLAlchemy de la base cible (défaut : DATAFLOW_DATABASE_URL).",
    )
    parseur.add_argument(
        "--sans-nettoyage",
        action="store_true",
        help="Ne pas supprimer les objets existants avant restauration.",
    )
    args = parseur.parse_args()
    try:
        contenu = verifier_sauvegarde(args.sauvegarde)
        restaurer(args.sauvegarde, url=args.url, propre=not args.sans_nettoyage)
    except SauvegardeError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    cible = args.url or parametres_connexion().database
    print(f"Restauration terminée : {args.sauvegarde} -> {cible} ({len(contenu)} entrées)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
