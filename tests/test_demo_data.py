"""Tests portant sur le jeu de démonstration sales_dirty.csv."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

COLONNES = [
    "transaction_id",
    "source_id",
    "sale_date",
    "quantity",
    "unit_price",
    "currency",
    "customer_key",
    "product_key",
    "customer_name",
    "customer_country",
    "product_name",
    "product_category",
]
CLIENTS_CONNUS = {f"CUS-{numero:04d}" for numero in range(1, 41)}
DEVISES_CONNUES = {"EUR", "USD", "GBP", "XOF"}


def _lire(chemin: Path) -> pd.DataFrame:
    return pd.read_csv(chemin, dtype=str, keep_default_na=False, encoding="utf-8")


def _date_iso_valide(valeur: str) -> bool:
    """Vrai si la valeur est une date ISO 8601 réelle."""
    try:
        datetime.strptime(valeur, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _date_fr_valide(valeur: str) -> bool:
    """Vrai si la valeur est une date JJ/MM/AAAA réelle."""
    try:
        datetime.strptime(valeur, "%d/%m/%Y")
    except ValueError:
        return False
    return True


def test_fichier_brut_lisible(dossier_demo: Path) -> None:
    df = _lire(dossier_demo / "sales_dirty.csv")
    assert len(df) == 1000
    assert list(df.columns) == COLONNES
    assert df["source_id"].nunique() == 3
    assert df["transaction_id"].str.startswith("TXN-2026-").all()


def test_defauts_attendus_presents(dossier_demo: Path) -> None:
    df = _lire(dossier_demo / "sales_dirty.csv")
    dates = df["sale_date"].str.strip()
    quantite = pd.to_numeric(df["quantity"], errors="coerce")
    prix = pd.to_numeric(df["unit_price"], errors="coerce")

    assert int(df.duplicated(subset=["transaction_id"]).sum()) == 27
    assert int(dates.eq("").sum()) == 15
    assert (
        int((dates.ne("") & ~dates.map(_date_iso_valide) & ~dates.map(_date_fr_valide)).sum()) == 12
    )
    assert int(dates.map(_date_fr_valide).sum()) == 70
    assert int(quantite.eq(0).sum()) == 8
    assert int(quantite.lt(0).sum()) == 10
    assert int(prix.lt(0).sum()) == 6
    assert int((~df["currency"].str.strip().str.upper().isin(DEVISES_CONNUES)).sum()) == 14
    assert int(df["currency"].map(lambda v: v != v.strip().upper()).sum()) == 40
    assert int((~df["customer_key"].isin(CLIENTS_CONNUS)).sum()) == 18


def test_fichier_propre_attendu(dossier_demo: Path) -> None:
    propre = _lire(dossier_demo / "sales_clean.csv")
    assert len(propre) == 890
    assert propre["transaction_id"].is_unique
    assert propre["sale_date"].map(_date_iso_valide).all()
    assert propre["currency"].isin(DEVISES_CONNUES).all()
    assert propre["customer_key"].isin(CLIENTS_CONNUS).all()
    assert pd.to_numeric(propre["quantity"]).gt(0).all()
    assert pd.to_numeric(propre["unit_price"]).ge(0).all()
    assert list(propre.columns) == COLONNES
