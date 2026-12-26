"""Tests d'intégration de l'import CSV/XLSX vers PostgreSQL.

Ces tests demandent une base PostgreSQL migrée. Ils sont ignorés si la base
n'est pas joignable.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from app.config import get_settings
from app.db.session import build_engine
from app.extractors import import_file
from app.models import ImportFile, RawRecord, RejectedRecord
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

FIXTURES = Path(__file__).resolve().parent / "fixtures"

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1 FROM import_files LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _csv_unique(tmp_path: Path) -> Path:
    contenu = (FIXTURES / "sample_sales.csv").read_text(encoding="utf-8")
    marque = uuid.uuid4().hex[:8]
    contenu = contenu.replace("TXN-2026-90000", f"TXN-2026-{marque[-1]}")
    contenu = contenu.replace("TXN-2026-900001", f"TXN-{marque}-A")
    contenu = contenu.replace("TXN-2026-900002", f"TXN-{marque}-B")
    contenu = contenu.replace("TXN-2026-900003", f"TXN-{marque}-C")
    fichier = tmp_path / f"ventes_{marque}.csv"
    fichier.write_text(contenu, encoding="utf-8")
    return fichier


def _nettoyer(session: Session, checksums: list[str]) -> None:
    fichiers = session.scalars(
        select(ImportFile).where(ImportFile.checksum_sha256.in_(checksums))
    ).all()
    for fichier in fichiers:
        session.delete(fichier)
    session.commit()


def test_import_csv_puis_doublon(tmp_path: Path, session_db: Session) -> None:
    fichier = _csv_unique(tmp_path)
    premier = import_file(fichier, session_db)
    checksums = [premier.checksum_sha256]
    try:
        assert premier.status == "imported"
        assert premier.rows_read == 3
        assert premier.rows_inserted == 3
        assert premier.rows_rejected == 0
        assert premier.file_id is not None
        nb_bruts = session_db.scalar(
            select(func.count(RawRecord.id)).where(RawRecord.file_id == premier.file_id)
        )
        assert nb_bruts == 3

        second = import_file(fichier, session_db)
        assert second.status == "duplicate"
        assert second.rows_inserted == 0
        assert second.file_id == premier.file_id
        assert second.rows_read == 3
        nb_bruts_apres = session_db.scalar(
            select(func.count(RawRecord.id)).where(RawRecord.file_id == premier.file_id)
        )
        assert nb_bruts_apres == 3
    finally:
        _nettoyer(session_db, checksums)


def test_import_csv_lignes_malformees(tmp_path: Path, session_db: Session) -> None:
    contenu = (FIXTURES / "sample_malformed.csv").read_text(encoding="utf-8")
    marque = uuid.uuid4().hex[:8]
    contenu = contenu.replace("TXN-2026-91000", f"TXN-{marque}-")
    fichier = tmp_path / f"malformed_{marque}.csv"
    fichier.write_text(contenu, encoding="utf-8")

    rapport = import_file(fichier, session_db)
    try:
        assert rapport.status == "imported"
        assert rapport.rows_read == 3
        assert rapport.rows_inserted == 2
        assert rapport.rows_rejected == 1
        assert rapport.rejections[0]["rule_code"] == "IMPORT_COLONNES"
        assert rapport.file_id is not None
        rejets = session_db.scalars(
            select(RejectedRecord).where(RejectedRecord.file_id == rapport.file_id)
        ).all()
        assert len(rejets) == 1
        assert "Nombre de colonnes incorrect" in rejets[0].reason
    finally:
        _nettoyer(session_db, [rapport.checksum_sha256])


def test_import_fichier_colonnes_manquantes(tmp_path: Path, session_db: Session) -> None:
    contenu = (FIXTURES / "sample_missing_columns.csv").read_text(encoding="utf-8")
    marque = uuid.uuid4().hex[:8]
    contenu = contenu.replace("TXN-2026-920001", f"TXN-{marque}")
    fichier = tmp_path / f"colonnes_{marque}.csv"
    fichier.write_text(contenu, encoding="utf-8")

    rapport = import_file(fichier, session_db)
    try:
        assert rapport.status == "rejected"
        assert rapport.rows_inserted == 0
        assert "currency" in rapport.missing_columns
        assert rapport.rejections[0]["rule_code"] == "IMPORT_COLONNES"
        assert rapport.file_id is not None
        nb_bruts = session_db.scalar(
            select(func.count(RawRecord.id)).where(RawRecord.file_id == rapport.file_id)
        )
        assert nb_bruts == 0
    finally:
        _nettoyer(session_db, [rapport.checksum_sha256])


def test_import_xlsx(tmp_path: Path, session_db: Session) -> None:
    from app.extractors.file_reader import COLONNES_SOURCE
    from openpyxl import Workbook

    classeur = Workbook()
    feuille = classeur.active
    assert feuille is not None
    feuille.title = "ventes"
    feuille.append(list(COLONNES_SOURCE))
    marque = uuid.uuid4().hex[:8]
    feuille.append(
        [
            f"TXN-{marque}-X",
            "SRC-POS-01",
            "2026-03-04",
            2,
            12.5,
            "EUR",
            "CUS-0001",
            "PRD-01",
            "Awa Diallo",
            "Sénégal",
            "Sac en coton bio",
            "Accessoires",
        ]
    )
    chemin = tmp_path / f"ventes_{marque}.xlsx"
    classeur.save(chemin)

    rapport = import_file(chemin, session_db)
    try:
        assert rapport.status == "imported"
        assert rapport.sheet_name == "ventes"
        assert rapport.rows_inserted == 1
        assert rapport.rows_rejected == 0
        assert rapport.file_id is not None
        brut = session_db.scalar(select(RawRecord).where(RawRecord.file_id == rapport.file_id))
        assert brut is not None
        assert brut.payload["transaction_id"] == f"TXN-{marque}-X"
    finally:
        _nettoyer(session_db, [rapport.checksum_sha256])


def test_base_de_test_joignable() -> None:
    from app.api.routes.health import verifier_base

    assert verifier_base(get_settings().database_url) == "ok"
