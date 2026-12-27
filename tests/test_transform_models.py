"""Tests de normalisation et des modèles Pydantic stricts."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from hashlib import sha256

import pytest
from app.transform.models import ClientNormalise, ProduitNormalise, SaleNormalise
from app.transform.normalisation import (
    hacher_email,
    nettoyer_chaine,
    normaliser_devise,
    normaliser_email,
    parse_date,
    parse_decimal,
    parse_quantite,
)
from pydantic import ValidationError


def _vente_brute(**surcharges: object) -> dict[str, object]:
    valeurs: dict[str, object] = {
        "transaction_id": "  TXN-2026-000042 ",
        "source_id": " SRC-WEB-03 ",
        "sale_date": "05/04/2026",
        "quantity": "1 200",
        "unit_price": "1 234,50",
        "currency": " eur ",
        "customer_key": " CUS-0002 ",
        "product_key": " PRD-04 ",
        "customer_name": "  Bruno Lefèvre ",
        "customer_country": " France ",
        "product_name": " Carnet A5 recyclé ",
        "product_category": "Papeterie",
    }
    valeurs.update(surcharges)
    return valeurs


def test_normalisation_texte_et_email() -> None:
    assert nettoyer_chaine("  Awa\u00a0Diallo \t") == "Awa Diallo"
    assert nettoyer_chaine(None) == ""
    assert normaliser_email("  John.DOE@Example.COM ") == "john.doe@example.com"
    assert normaliser_devise(" usd ") == "USD"
    assert hacher_email("john@example.com") == sha256(b"john@example.com").hexdigest()


def test_parse_date_iso_et_fr() -> None:
    assert parse_date("2026-03-04") == date(2026, 3, 4)
    assert parse_date("04/03/2026") == date(2026, 3, 4)
    assert parse_date("31/02/2026") is None
    assert parse_date("") is None
    assert parse_date("not-a-date") is None


def test_parse_decimal_separateurs() -> None:
    assert parse_decimal("12.50") == Decimal("12.50")
    assert parse_decimal("12,50") == Decimal("12.50")
    assert parse_decimal("1 234,50") == Decimal("1234.50")
    assert parse_decimal("1\u00a0234,50") == Decimal("1234.50")
    assert parse_decimal("1,234.50") == Decimal("1234.50")
    assert parse_decimal("1.234,50") == Decimal("1234.50")
    assert parse_decimal("1,000") == Decimal("1000")
    assert parse_decimal("abc") is None
    assert parse_decimal("") is None


def test_parse_quantite_entier() -> None:
    assert parse_quantite("5") == 5
    assert parse_quantite("1 000") == 1000
    assert parse_quantite("2.0") == 2
    assert parse_quantite("2.5") is None
    assert parse_quantite("abc") is None


def test_sale_normalise_nette_et_type() -> None:
    vente = SaleNormalise.model_validate(_vente_brute())
    assert vente.transaction_id == "TXN-2026-000042"
    assert vente.source_id == "SRC-WEB-03"
    assert vente.sale_date == date(2026, 4, 5)
    assert vente.quantity == 1200
    assert vente.unit_price == Decimal("1234.50")
    assert vente.currency == "EUR"
    assert vente.customer_name == "Bruno Lefèvre"
    assert vente.amount == Decimal("1481400.00")
    assert vente.model_dump(mode="json")["sale_date"] == "2026-04-05"


def test_sale_normalise_refuse_valeurs_invalides() -> None:
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(quantity="-1"))
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(sale_date="2026-13-45"))
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(currency="XYZ"))
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(source_id="SRC-INCONNUE"))
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(champ_supplementaire="x"))
    with pytest.raises(ValidationError):
        SaleNormalise.model_validate(_vente_brute(unit_price="12.345"))


def test_client_normalise_email_et_empreinte() -> None:
    client = ClientNormalise.model_validate(
        {
            "customer_key": " CUS-0007 ",
            "name": "  Gaston Amoussou ",
            "country": " Bénin ",
            "email": "  Gaston.Amoussou@Example.COM ",
        }
    )
    assert client.customer_key == "CUS-0007"
    assert client.name == "Gaston Amoussou"
    assert client.email == "gaston.amoussou@example.com"
    assert client.hashed_email == sha256(b"gaston.amoussou@example.com").hexdigest()


def test_client_normalise_texte_vide_devient_none() -> None:
    client = ClientNormalise.model_validate(
        {"customer_key": "CUS-0001", "name": "  ", "country": "", "email": "   "}
    )
    assert client.name is None
    assert client.country is None
    assert client.email is None
    assert client.hashed_email is None


def test_client_normalise_refuse_cle_ou_email_invalide() -> None:
    with pytest.raises(ValidationError):
        ClientNormalise.model_validate({"customer_key": "CLIENT-1"})
    with pytest.raises(ValidationError):
        ClientNormalise.model_validate({"customer_key": "CUS-0001", "email": "pas-un-email"})


def test_produit_normalise() -> None:
    produit = ProduitNormalise.model_validate(
        {
            "product_key": " PRD-05 ",
            "name": "  Casque audio filaire ",
            "category": "Électronique",
            "default_unit_price": "1 234,50",
        }
    )
    assert produit.product_key == "PRD-05"
    assert produit.name == "Casque audio filaire"
    assert produit.category == "Électronique"
    assert produit.default_unit_price == Decimal("1234.50")


def test_produit_normalise_refuse_valeurs_invalides() -> None:
    with pytest.raises(ValidationError):
        ProduitNormalise.model_validate({"product_key": "PRD-1"})
    with pytest.raises(ValidationError):
        ProduitNormalise.model_validate({"product_key": "PRD-01", "category": "Jouets"})
    with pytest.raises(ValidationError):
        ProduitNormalise.model_validate({"product_key": "PRD-01", "default_unit_price": "-5"})
