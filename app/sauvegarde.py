"""Sauvegarde et restauration PostgreSQL via ``pg_dump`` et ``pg_restore``.

Le format retenu est le format personnalisé (``custom``) : compressé, restaurable
avec ``pg_restore``, et vérifié par empreinte SHA-256. Le mot de passe n'est
jamais placé sur la ligne de commande : il passe par la variable
d'environnement ``PGPASSWORD`` du sous-processus.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import psycopg
from sqlalchemy.engine import make_url

from app.config import get_settings

SCHEMA_VALIDE = re.compile(r"^[a-z_][a-z0-9_]*$")


class SauvegardeError(RuntimeError):
    """Erreur pendant une sauvegarde ou une restauration."""


@dataclass(frozen=True)
class InfosSauvegarde:
    """Métadonnées d'une sauvegarde produite sur disque."""

    chemin: Path
    taille_octets: int
    sha256: str
    duree_secondes: float
    base: str
    format: str = "custom"


@dataclass(frozen=True)
class ConnexionPg:
    """Paramètres de connexion extraits de l'URL SQLAlchemy."""

    host: str
    port: int
    user: str
    password: str
    database: str

    def environnement(self) -> dict[str, str]:
        env = os.environ.copy()
        env["PGPASSWORD"] = self.password
        return env

    def arguments_cli(self) -> list[str]:
        return [
            "--host",
            self.host,
            "--port",
            str(self.port),
            "--username",
            self.user,
            "--dbname",
            self.database,
        ]


def parametres_connexion(url: str | None = None) -> ConnexionPg:
    """Extrait hôte, port, utilisateur, mot de passe et base depuis l'URL."""
    url_effective = url or get_settings().database_url
    parsed = make_url(url_effective)
    return ConnexionPg(
        host=parsed.host or "127.0.0.1",
        port=parsed.port or 5432,
        user=parsed.username or "dataflow",
        password=parsed.password or "",
        database=parsed.database or "dataflow_etl",
    )


def _trouver_outil(nom: str) -> str:
    chemin = shutil.which(nom)
    if chemin is None:
        raise SauvegardeError(
            f"Outil introuvable dans le PATH : {nom} (installer le client PostgreSQL)"
        )
    return chemin


def _executer(commande: list[str], *, env: dict[str, str], capture: bool = False) -> str:
    resultat = subprocess.run(
        commande,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if resultat.returncode != 0:
        detail = (resultat.stderr or resultat.stdout or "").strip()
        raise SauvegardeError(f"Échec de {Path(commande[0]).name} : {detail}")
    return resultat.stdout if capture else ""


def _sha256_fichier(chemin: Path) -> str:
    empreinte = hashlib.sha256()
    with chemin.open("rb") as fichier:
        for bloc in iter(lambda: fichier.read(1024 * 1024), b""):
            empreinte.update(bloc)
    return empreinte.hexdigest()


def sauvegarder(
    destination: Path | str,
    *,
    url: str | None = None,
    pg_dump: str | None = None,
) -> InfosSauvegarde:
    """Crée une sauvegarde ``pg_dump`` au format personnalisé.

    La base source reste accessible : ``pg_dump`` prend un instantané cohérent
    sans bloquer les lectures (RPO visé : 24 h, RTO visé : 2 h).
    """
    chemin = Path(destination)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    connexion = parametres_connexion(url)
    outil = _trouver_outil(pg_dump or "pg_dump")
    commande = [
        outil,
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--file",
        str(chemin),
        *connexion.arguments_cli(),
    ]
    debut = time.perf_counter()
    _executer(commande, env=connexion.environnement())
    duree = time.perf_counter() - debut
    if not chemin.exists() or chemin.stat().st_size == 0:
        raise SauvegardeError(f"Sauvegarde vide ou absente : {chemin}")
    return InfosSauvegarde(
        chemin=chemin,
        taille_octets=chemin.stat().st_size,
        sha256=_sha256_fichier(chemin),
        duree_secondes=duree,
        base=connexion.database,
    )


def verifier_sauvegarde(
    sauvegarde: Path | str,
    *,
    pg_restore: str | None = None,
) -> list[str]:
    """Liste la table des matières d'une sauvegarde (contrôle d'intégrité)."""
    chemin = Path(sauvegarde)
    if not chemin.exists():
        raise SauvegardeError(f"Sauvegarde introuvable : {chemin}")
    outil = _trouver_outil(pg_restore or "pg_restore")
    sortie = _executer([outil, "--list", str(chemin)], env=os.environ.copy(), capture=True)
    return [ligne for ligne in sortie.splitlines() if ligne.strip()]


def restaurer(
    sauvegarde: Path | str,
    *,
    url: str | None = None,
    propre: bool = True,
    pg_restore: str | None = None,
) -> None:
    """Restaure une sauvegarde dans la base cible.

    La base cible doit exister. Avec ``propre=True`` (défaut), les objets déjà
    présents sont supprimés puis recréés (``--clean --if-exists``). Pour un test
    sans risque, restaurer dans une base dédiée ou vider la base avant.
    """
    chemin = Path(sauvegarde)
    if not chemin.exists():
        raise SauvegardeError(f"Sauvegarde introuvable : {chemin}")
    connexion = parametres_connexion(url)
    outil = _trouver_outil(pg_restore or "pg_restore")
    commande = [
        outil,
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
        *(["--clean", "--if-exists"] if propre else []),
        *connexion.arguments_cli(),
        str(chemin),
    ]
    _executer(commande, env=connexion.environnement())


def _sql_schema_depuis_sauvegarde(sauvegarde: Path, *, pg_restore: str, env: dict[str, str]) -> str:
    sortie = _executer(
        [pg_restore, "--no-owner", "--no-privileges", "--file", "-", str(sauvegarde)],
        env=env,
        capture=True,
    )
    return sortie


def _executer_sql(sql: str, connexion: ConnexionPg, *extra: str) -> None:
    with tempfile.NamedTemporaryFile(
        "w", suffix=".sql", encoding="utf-8", delete=False, newline="\n"
    ) as fichier:
        fichier.write(sql)
        chemin = Path(fichier.name)
    try:
        psql = _trouver_outil("psql")
        _executer(
            [
                psql,
                "-v",
                "ON_ERROR_STOP=1",
                *connexion.arguments_cli(),
                *extra,
                "-f",
                str(chemin),
            ],
            env=connexion.environnement(),
        )
    finally:
        chemin.unlink(missing_ok=True)


def restaurer_dans_schema(
    sauvegarde: Path | str,
    schema: str,
    *,
    url: str | None = None,
    pg_restore: str | None = None,
) -> dict[str, int]:
    """Restaure une sauvegarde dans un schéma temporaire de la même base.

    Utile pour tester réellement ``pg_dump`` + ``pg_restore`` sans privilège de
    création de base : le SQL produit par ``pg_restore`` est redirigé de
    ``public`` vers ``schema``. Renvoie le nombre de lignes restaurées par table.
    """
    if not SCHEMA_VALIDE.match(schema):
        raise SauvegardeError(f"Nom de schéma invalide : {schema!r}")
    chemin = Path(sauvegarde)
    if not chemin.exists():
        raise SauvegardeError(f"Sauvegarde introuvable : {chemin}")
    connexion = parametres_connexion(url)
    outil = _trouver_outil(pg_restore or "pg_restore")
    sql_origine = _sql_schema_depuis_sauvegarde(
        chemin, pg_restore=outil, env=connexion.environnement()
    )
    sql_redirige = sql_origine.replace("public.", f"{schema}.")
    _executer_sql(f"CREATE SCHEMA {schema};\n", connexion)
    try:
        _executer_sql(sql_redirige, connexion)
        return compter_lignes_schema(connexion, schema)
    finally:
        supprimer_schema(connexion, schema)


def _connexion_psycopg(connexion: ConnexionPg) -> psycopg.Connection[tuple[object, ...]]:
    return psycopg.connect(
        host=connexion.host,
        port=connexion.port,
        user=connexion.user,
        password=connexion.password,
        dbname=connexion.database,
        connect_timeout=5,
    )


def compter_lignes_schema(connexion: ConnexionPg, schema: str) -> dict[str, int]:
    """Compte les lignes de chaque table d'un schéma."""
    if not SCHEMA_VALIDE.match(schema):
        raise SauvegardeError(f"Nom de schéma invalide : {schema!r}")
    comptes: dict[str, int] = {}
    with _connexion_psycopg(connexion) as conn:
        tables = [
            ligne[0]
            for ligne in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = %s ORDER BY table_name",
                (schema,),
            ).fetchall()
        ]
        for table in tables:
            valeur = conn.execute(f'SELECT count(*) FROM "{schema}"."{table}"').fetchone()
            comptes[str(table)] = int(str(valeur[0])) if valeur is not None else 0
    return comptes


def supprimer_schema(connexion: ConnexionPg, schema: str) -> None:
    """Supprime un schéma de test et tous ses objets."""
    if not SCHEMA_VALIDE.match(schema):
        raise SauvegardeError(f"Nom de schéma invalide : {schema!r}")
    with _connexion_psycopg(connexion) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        conn.commit()
