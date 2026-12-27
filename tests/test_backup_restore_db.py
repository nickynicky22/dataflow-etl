"""Sauvegarde et restauration réelles (pg_dump + pg_restore) sur PostgreSQL.

Le test crée une sauvegarde dans un dossier temporaire, vérifie son empreinte et
sa table des matières, puis la restaure dans un schéma temporaire de la même
base (sans privilège de création de base) et compare les volumes table par
table. Il est ignoré si PostgreSQL ou les outils ``pg_dump`` / ``psql`` manquent.
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

import pytest
from app.db.session import build_engine
from app.sauvegarde import (
    SauvegardeError,
    compter_lignes_schema,
    parametres_connexion,
    restaurer_dans_schema,
    sauvegarder,
    verifier_sauvegarde,
)
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

pytestmark = pytest.mark.integration


def _base_disponible() -> bool:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        return False
    finally:
        moteur.dispose()
    return True


def test_sauvegarde_pg_dump_puis_restauration_reelle(tmp_path: Path) -> None:
    if not _base_disponible():
        pytest.skip("PostgreSQL migré (0006) non disponible")
    if not all(shutil.which(outil) for outil in ("pg_dump", "pg_restore", "psql")):
        pytest.skip("Outils PostgreSQL pg_dump/pg_restore/psql absents du PATH")

    destination = tmp_path / "dataflow_etl_test.dump"
    infos = sauvegarder(destination)
    assert infos.chemin == destination
    assert infos.taille_octets > 0
    assert len(infos.sha256) == 64
    assert destination.stat().st_size == infos.taille_octets
    assert infos.duree_secondes >= 0

    contenu = verifier_sauvegarde(destination)
    assert any("TABLE" in ligne and "sales" in ligne for ligne in contenu)
    assert any("app_users" in ligne for ligne in contenu)

    connexion = parametres_connexion()
    schema = f"restore_test_{uuid.uuid4().hex[:8]}"
    comptes_restaures = restaurer_dans_schema(destination, schema)
    assert "sales" in comptes_restaures
    assert "pipeline_runs" in comptes_restaures
    assert "app_users" in comptes_restaures
    assert "alembic_version" in comptes_restaures

    # La source n'a pas bougé et les volumes restaurés sont identiques.
    comptes_source = compter_lignes_schema(connexion, "public")
    for table, nombre in comptes_restaures.items():
        assert comptes_source[table] == nombre, table
    # Le schéma temporaire est supprimé après la restauration.
    from app.sauvegarde import _connexion_psycopg

    with _connexion_psycopg(connexion) as conn:
        reste = conn.execute(
            "SELECT count(*) FROM information_schema.schemata WHERE schema_name = %s",
            (schema,),
        ).fetchone()
    assert reste is not None and int(str(reste[0])) == 0


def test_sauvegarde_refuse_un_schema_invalide(tmp_path: Path) -> None:
    if not all(shutil.which(outil) for outil in ("pg_dump", "pg_restore", "psql")):
        pytest.skip("Outils PostgreSQL absents du PATH")
    if not _base_disponible():
        pytest.skip("PostgreSQL migré (0006) non disponible")
    destination = tmp_path / "test.dump"
    sauvegarder(destination)
    with pytest.raises(SauvegardeError, match="schéma invalide"):
        restaurer_dans_schema(destination, "public; DROP TABLE sales")


def test_restauration_sauvegarde_introuvable(tmp_path: Path) -> None:
    with pytest.raises(SauvegardeError, match="introuvable"):
        restaurer_dans_schema(tmp_path / "absent.dump", "restore_test_x")
