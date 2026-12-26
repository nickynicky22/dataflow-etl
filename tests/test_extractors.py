"""Tests unitaires de lecture CSV/XLSX et de validation de fichiers."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from app.extractors import file_reader
from app.extractors.file_reader import (
    COLONNES_SOURCE,
    FileImportError,
    calculer_checksum,
    checksum_ligne,
    controler_fichier,
    detecter_colonnes,
    lire_fichier,
    read_csv,
    read_xlsx,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_checksum_fichier_sha256() -> None:
    chemin = FIXTURES / "sample_sales.csv"
    attendu = hashlib.sha256(chemin.read_bytes()).hexdigest()
    assert calculer_checksum(chemin) == attendu


def test_checksum_ligne_canonique() -> None:
    a = {"b": "2", "a": "1"}
    b = {"a": "1", "b": "2"}
    assert checksum_ligne(a) == checksum_ligne(b)
    assert checksum_ligne(a) != checksum_ligne({"a": "1", "b": "3"})


def test_controler_fichier_refuse_extension(tmp_path: Path) -> None:
    fichier = tmp_path / "donnees.txt"
    fichier.write_text("x", encoding="utf-8")
    with pytest.raises(FileImportError, match="Extension"):
        controler_fichier(fichier)


def test_controler_fichier_refuse_taille(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fichier = tmp_path / "gros.csv"
    fichier.write_text("a,b\n1,2\n", encoding="utf-8")
    monkeypatch.setattr(file_reader, "TAILLE_MAX_OCTETS", 2)
    with pytest.raises(FileImportError, match="volumineux"):
        controler_fichier(fichier)


def test_controler_fichier_introuvable(tmp_path: Path) -> None:
    with pytest.raises(FileImportError, match="introuvable"):
        controler_fichier(tmp_path / "absent.csv")


def test_detecter_colonnes() -> None:
    manquantes, supplementaires = detecter_colonnes(
        ["transaction_id", "source_id", "extra"], ["transaction_id", "source_id", "currency"]
    )
    assert manquantes == ["currency"]
    assert supplementaires == ["extra"]


def test_read_csv_fichier_exemple() -> None:
    resultat = read_csv(FIXTURES / "sample_sales.csv")
    assert resultat.extension == ".csv"
    assert resultat.encoding == "utf-8"
    assert resultat.delimiter == ","
    assert resultat.columns == list(COLONNES_SOURCE)
    assert resultat.missing_columns == []
    assert resultat.extra_columns == []
    assert resultat.rows_read == 3
    assert len(resultat.rows) == 3
    numero, premiere = resultat.rows[0]
    assert numero == 2
    assert premiere["transaction_id"] == "TXN-2026-900001"
    assert premiere["customer_key"] == "CUS-0001"
    assert premiere["product_key"] == "PRD-01"


def test_read_csv_detecte_point_virgule(tmp_path: Path) -> None:
    fichier = tmp_path / "point_virgule.csv"
    entete = ";".join(COLONNES_SOURCE)
    valeurs = ";".join(
        [
            "TXN-2026-940001",
            "SRC-POS-01",
            "2026-03-04",
            "1",
            "10.00",
            "EUR",
            "CUS-0001",
            "PRD-01",
            "Awa Diallo",
            "Sénégal",
            "Sac en coton bio",
            "Accessoires",
        ]
    )
    fichier.write_text(f"{entete}\n{valeurs}\n", encoding="utf-8")
    resultat = read_csv(fichier)
    assert resultat.delimiter == ";"
    assert len(resultat.rows) == 1
    assert resultat.rows[0][1]["currency"] == "EUR"


def test_read_csv_lignes_malformees() -> None:
    resultat = read_csv(FIXTURES / "sample_malformed.csv")
    assert resultat.rows_read == 3
    assert len(resultat.rows) == 2
    assert len(resultat.rejected) == 1
    rejet = resultat.rejected[0]
    assert rejet.row_number == 3
    assert rejet.rule_code == "IMPORT_COLONNES"
    assert "Nombre de colonnes incorrect" in rejet.reason


def test_read_csv_colonnes_manquantes() -> None:
    resultat = read_csv(FIXTURES / "sample_missing_columns.csv")
    assert len(resultat.missing_columns) == 5
    assert "currency" in resultat.missing_columns
    assert resultat.rows == []


def test_read_csv_vide(tmp_path: Path) -> None:
    fichier = tmp_path / "vide.csv"
    fichier.write_text("", encoding="utf-8")
    with pytest.raises(FileImportError, match="vide"):
        read_csv(fichier)


def test_read_xlsx_fichier_exemple() -> None:
    resultat = read_xlsx(FIXTURES / "sample_sales.xlsx")
    assert resultat.extension == ".xlsx"
    assert resultat.sheet_name == "ventes"
    assert resultat.columns == list(COLONNES_SOURCE)
    assert resultat.rows_read == 3
    premiere = resultat.rows[0][1]
    assert premiere["transaction_id"] == "TXN-2026-930001"
    assert premiere["quantity"] == "2"
    assert premiere["sale_date"] == "2026-03-04"


def test_read_xlsx_feuille_inconnue() -> None:
    with pytest.raises(FileImportError, match="introuvable"):
        read_xlsx(FIXTURES / "sample_sales.xlsx", sheet_name="absente")


def test_lire_fichier_resout_extension() -> None:
    assert lire_fichier(FIXTURES / "sample_sales.csv").extension == ".csv"
    assert lire_fichier(FIXTURES / "sample_sales.xlsx").extension == ".xlsx"
