"""Tests des contrats de données versionnés et de la détection de dérive (F14)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from app.cli import main as cli_main
from app.contracts import (
    ContractError,
    charger_contrat,
    detecter_derive,
    detecter_derive_fichier,
    lister_contrats,
)

RACINE = Path(__file__).resolve().parents[1]
DEMO = RACINE / "data" / "demo"


def test_les_trois_contrats_versionnes_sont_charges() -> None:
    contrats = lister_contrats()
    assert {"clients", "produits", "ventes"} <= set(contrats)
    for entite in ("clients", "produits", "ventes"):
        contrat = charger_contrat(entite)
        assert contrat.contract == entite
        assert contrat.version
        assert contrat.fields
        assert any(champ.required for champ in contrat.fields)
        assert all(champ.rules is not None for champ in contrat.fields)


def test_contrat_par_chemin_et_liste_des_champs() -> None:
    contrat = charger_contrat(RACINE / "contracts" / "ventes.v1.json")
    noms = contrat.noms_champs
    assert "transaction_id" in noms
    assert "sale_date" in noms
    assert contrat.champ("quantity") is not None
    assert contrat.champ("inconnu") is None
    assert contrat.champ("quantity").required is True  # type: ignore[union-attr]


def test_contrat_introuvable_ou_invalide(tmp_path: Path) -> None:
    with pytest.raises(ContractError):
        charger_contrat("entite_absente")
    invalide = tmp_path / "mauvais.json"
    invalide.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(ContractError):
        charger_contrat(invalide)
    sans_champs = tmp_path / "vide.json"
    sans_champs.write_text(json.dumps({"contract": "x", "version": "1", "entity": "x"}), "utf-8")
    with pytest.raises(ContractError):
        charger_contrat(sans_champs)
    doublon = tmp_path / "doublon.json"
    doublon.write_text(
        json.dumps(
            {
                "contract": "x",
                "version": "1",
                "entity": "x",
                "fields": [
                    {"name": "a", "type": "string"},
                    {"name": "a", "type": "string"},
                ],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ContractError):
        charger_contrat(doublon)


def test_jeu_propre_sans_derive() -> None:
    contrat = charger_contrat("ventes")
    rapport = detecter_derive_fichier(contrat, DEMO / "sales_clean.csv")
    assert rapport.en_derive is False
    assert rapport.ecarts == []
    assert rapport.lignes_analysees == 890
    assert rapport.to_dict()["en_derive"] is False
    assert "Aucune dérive détectée" in rapport.to_text()


def test_jeu_sale_en_derive_avec_rapport_clair() -> None:
    contrat = charger_contrat("ventes")
    rapport = detecter_derive_fichier(contrat, DEMO / "sales_dirty.csv")
    assert rapport.en_derive is True
    categories = {ecart.categorie for ecart in rapport.ecarts}
    champs = {ecart.champ for ecart in rapport.ecarts}
    assert "valeur_obligatoire_manquante" in categories
    assert "format_invalide" in categories
    assert "borne_invalide" in categories
    assert "domaine_invalide" in categories
    assert "quantity" in champs
    assert "sale_date" in champs
    assert "unit_price" in champs
    assert "currency" in champs
    texte = rapport.to_text()
    assert "Dérive détectée" in texte
    assert "valeur_obligatoire_manquante" in texte
    donnees = rapport.to_dict()
    assert donnees["nombre_ecarts"] == len(rapport.ecarts)
    assert all(ecart["nombre"] >= 1 for ecart in donnees["ecarts"])
    assert all(len(ecart["exemples"]) <= 5 for ecart in donnees["ecarts"])


def test_structure_colonnes_manquantes_et_inattendues() -> None:
    contrat = charger_contrat("clients")
    lignes: list[dict[str, Any]] = [
        {"customer_key": "CUS-0001", "name": "Awa", "extra": "x"},
        {"customer_key": "CUS-0002", "name": "Kofi", "extra": "y"},
    ]
    rapport = detecter_derive(contrat, ["customer_key", "name", "extra"], lignes, "clients.csv")
    par_champ = {ecart.champ: ecart for ecart in rapport.ecarts}
    assert par_champ["country"].categorie == "champ_manquant"
    assert par_champ["country"].gravite == "avertissement"
    assert par_champ["extra"].categorie == "champ_inattendu"
    assert par_champ["extra"].gravite == "avertissement"
    assert rapport.en_derive is True


def test_derive_de_type_format_domaine_et_bornes() -> None:
    contrat = charger_contrat("produits")
    lignes = [
        {
            "product_key": "PRD-1",
            "name": "x" * 201,
            "category": "Inconnue",
            "default_unit_price": "abc",
        },
        {
            "product_key": "PRD-02",
            "name": "Sac",
            "category": "Accessoires",
            "default_unit_price": "-5",
        },
        {
            "product_key": "PRD-03",
            "name": "Chaise",
            "category": "Maison",
            "default_unit_price": "12.999",
        },
    ]
    rapport = detecter_derive(
        contrat,
        ["product_key", "name", "category", "default_unit_price"],
        lignes,
        "produits.csv",
    )
    situations = {(ecart.champ, ecart.categorie) for ecart in rapport.ecarts}
    assert ("product_key", "format_invalide") in situations
    assert ("name", "longueur_invalide") in situations
    assert ("category", "domaine_invalide") in situations
    assert ("default_unit_price", "type_invalide") in situations
    assert ("default_unit_price", "borne_invalide") in situations
    bornes = [
        e.message
        for e in rapport.ecarts
        if e.champ == "default_unit_price" and e.categorie == "borne_invalide"
    ]
    assert any("minimum" in message for message in bornes)
    assert any("Décimales" in message for message in bornes)


def test_dates_iso_et_fr_acceptees_mais_pas_les_invalides() -> None:
    contrat = charger_contrat("ventes")
    base = {
        "transaction_id": "TXN-2026-000001",
        "source_id": "SRC-POS-01",
        "sale_date": "04/03/2026",
        "quantity": "2",
        "unit_price": "12.50",
        "currency": "EUR",
        "customer_key": "CUS-0001",
        "product_key": "PRD-01",
        "customer_name": "Awa Diallo",
        "customer_country": "Sénégal",
        "product_name": "Sac",
        "product_category": "Accessoires",
    }
    colonnes = list(base)
    ok = detecter_derive(contrat, colonnes, [base])
    assert ok.ecarts == []
    avec_iso = dict(base, sale_date="2026-03-04")
    assert detecter_derive(contrat, colonnes, [avec_iso]).ecarts == []
    avec_invalide = dict(base, sale_date="2026-13-45")
    rapport = detecter_derive(contrat, colonnes, [avec_invalide])
    assert any(e.champ == "sale_date" and e.categorie == "format_invalide" for e in rapport.ecarts)


def test_cli_contract_code_de_sortie_et_json(
    capsys: pytest.CaptureFixture[str],
) -> None:
    contrat_propre = str(RACINE / "contracts" / "ventes.v1.json")
    propre = str(DEMO / "sales_clean.csv")
    assert cli_main(["--log-level", "ERROR", "contract", contrat_propre, propre]) == 0
    sortie = capsys.readouterr().out
    assert "Aucune dérive détectée" in sortie

    sale = str(DEMO / "sales_dirty.csv")
    assert cli_main(["--log-level", "ERROR", "contract", "ventes", sale, "--json"]) == 1
    corps = json.loads(capsys.readouterr().out)
    assert corps["en_derive"] is True
    assert corps["ecarts"]

    assert cli_main(["--log-level", "ERROR", "contract", "inconnu", sale]) == 1
    assert "Erreur" in capsys.readouterr().err
