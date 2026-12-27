"""Sauvegarde PostgreSQL (pg_dump, format personnalisé) — Windows et Linux.

Usage :
    python scripts/backup_db.py                 # backups/dataflow_etl_AAAAMMJJ_HHMMSS.dump
    python scripts/backup_db.py --dossier D:/sauvegardes
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from app.sauvegarde import SauvegardeError, parametres_connexion, sauvegarder  # noqa: E402


def main() -> int:
    parseur = argparse.ArgumentParser(description="Sauvegarde pg_dump de DataFlow ETL.")
    parseur.add_argument(
        "--dossier",
        default=str(RACINE / "backups"),
        help="Dossier de sortie (ignoré par Git).",
    )
    args = parseur.parse_args()
    base = parametres_connexion().database
    horodatage = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    destination = Path(args.dossier) / f"{base}_{horodatage}.dump"
    try:
        infos = sauvegarder(destination)
    except SauvegardeError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "fichier": str(infos.chemin),
                "base": infos.base,
                "taille_octets": infos.taille_octets,
                "sha256": infos.sha256,
                "duree_secondes": round(infos.duree_secondes, 3),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
