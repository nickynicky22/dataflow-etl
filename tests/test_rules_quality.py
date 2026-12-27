"""Tests des règles qualité Q1 à Q10 (au moins un rejet et un passage par règle)."""

from __future__ import annotations

from typing import Any

import pytest
from app.quality.rules import REGLES, REGLES_PAR_CODE, ContexteQualite, evaluer_ligne


def _ligne(**surcharges: Any) -> dict[str, str]:
    valeurs: dict[str, str] = {
        "transaction_id": "TXN-2026-000001",
        "source_id": "SRC-POS-01",
        "sale_date": "2026-03-04",
        "quantity": "2",
        "unit_price": "12.50",
        "currency": "EUR",
        "customer_key": "CUS-0001",
        "product_key": "PRD-01",
        "customer_name": "Awa Diallo",
        "customer_country": "Sénégal",
        "product_name": "Sac en coton bio",
        "product_category": "Accessoires",
    }
    valeurs.update(surcharges)
    return valeurs


def _verifier(code: str, ligne: dict[str, str], contexte: ContexteQualite | None = None) -> Any:
    regle = REGLES_PAR_CODE[code]
    return regle.verifier(ligne, contexte or ContexteQualite())


def test_catalogue_complet_et_stable() -> None:
    assert [regle.code for regle in REGLES] == [f"Q{numero}" for numero in range(1, 11)]
    for regle in REGLES:
        assert regle.libelle
        assert regle.champ
        assert regle.severite in {"bloquante", "avertissement"}
    for code in [f"Q{numero}" for numero in range(1, 9)]:
        assert REGLES_PAR_CODE[code].severite == "bloquante"
    for code in ("Q9", "Q10"):
        assert REGLES_PAR_CODE[code].severite == "avertissement"


def test_q1_transaction_id_present_unique() -> None:
    contexte = ContexteQualite()
    assert _verifier("Q1", _ligne(), contexte).ok
    rejet = _verifier("Q1", _ligne(transaction_id="   "), ContexteQualite())
    assert not rejet.ok
    assert "obligatoire" in rejet.message
    doublon = _verifier("Q1", _ligne(transaction_id="TXN-2026-000001"), contexte)
    assert not doublon.ok
    assert "doublon" in doublon.message


def test_q2_sale_date_obligatoire() -> None:
    assert _verifier("Q2", _ligne()).ok
    rejet = _verifier("Q2", _ligne(sale_date="  "))
    assert not rejet.ok
    assert "obligatoire" in rejet.message


def test_q3_sale_date_valide() -> None:
    assert _verifier("Q3", _ligne(sale_date="2026-03-04")).ok
    assert _verifier("Q3", _ligne(sale_date="05/04/2026")).ok
    for invalide in ("2026-13-45", "31/02/2026", "not-a-date"):
        rejet = _verifier("Q3", _ligne(sale_date=invalide))
        assert not rejet.ok
        assert "Date invalide" in rejet.message
    # Ligne vide : Q2 s'en charge, Q3 ne redouble pas le rejet.
    assert _verifier("Q3", _ligne(sale_date="")).ok


def test_q4_quantity_positive_entiere() -> None:
    assert _verifier("Q4", _ligne(quantity="5")).ok
    assert _verifier("Q4", _ligne(quantity="1 000")).ok
    for invalide in ("0", "-3", "abc", "2.5", ""):
        rejet = _verifier("Q4", _ligne(quantity=invalide))
        assert not rejet.ok
        assert rejet.message


def test_q5_unit_price_positif_ou_nul() -> None:
    assert _verifier("Q5", _ligne(unit_price="0")).ok
    assert _verifier("Q5", _ligne(unit_price="1 234,50")).ok
    for invalide in ("-1", "abc", ""):
        rejet = _verifier("Q5", _ligne(unit_price=invalide))
        assert not rejet.ok
        assert rejet.message


def test_q6_currency_referentiel() -> None:
    assert _verifier("Q6", _ligne(currency="EUR")).ok
    assert _verifier("Q6", _ligne(currency=" eur ")).ok
    for invalide in ("XYZ", "€", ""):
        rejet = _verifier("Q6", _ligne(currency=invalide))
        assert not rejet.ok
        assert "Devise inconnue" in rejet.message


def test_q7_customer_referentiel() -> None:
    assert _verifier("Q7", _ligne(customer_key="CUS-0040")).ok
    rejet = _verifier("Q7", _ligne(customer_key="CUS-9107"))
    assert not rejet.ok
    assert "Client inconnu" in rejet.message


def test_q8_product_referentiel() -> None:
    assert _verifier("Q8", _ligne(product_key="PRD-12")).ok
    rejet = _verifier("Q8", _ligne(product_key="PRD-99"))
    assert not rejet.ok
    assert "Produit inconnu" in rejet.message


def test_q9_date_non_iso_avertissement() -> None:
    alerte = _verifier("Q9", _ligne(sale_date="05/04/2026"))
    assert not alerte.ok
    assert "non ISO" in alerte.message
    assert _verifier("Q9", _ligne(sale_date="2026-04-05")).ok


def test_q10_devise_non_normalisee_avertissement() -> None:
    alerte = _verifier("Q10", _ligne(currency="usd"))
    assert not alerte.ok
    assert "non normalisée" in alerte.message
    assert not _verifier("Q10", _ligne(currency=" EUR ")).ok
    assert _verifier("Q10", _ligne(currency="EUR")).ok


def test_plusieurs_regles_sur_une_meme_ligne() -> None:
    ligne = _ligne(
        sale_date="05/04/2026",
        currency="usd",
        customer_key="CUS-9999",
    )
    resultats = dict(evaluer_ligne(ligne, ContexteQualite()))
    bloquantes = [
        regle.code for regle, resultat in resultats.items() if not resultat.ok and regle.bloquante
    ]
    avertissements = [
        regle.code
        for regle, resultat in resultats.items()
        if not resultat.ok and not regle.bloquante
    ]
    assert bloquantes == ["Q7"]
    assert avertissements == ["Q9", "Q10"]


@pytest.mark.parametrize("code", [f"Q{numero}" for numero in range(1, 11)])
def test_chaque_regle_a_un_libelle_et_un_verificateur(code: str) -> None:
    regle = REGLES_PAR_CODE[code]
    resultat = regle.verifier(_ligne(), ContexteQualite())
    assert isinstance(resultat.ok, bool)
