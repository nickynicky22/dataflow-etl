"""Modèles Pydantic stricts pour clients, produits et ventes (semaine 2).

La normalisation (espaces, casse des e-mails, dates FR/ISO, séparateurs de
milliers, devises) s'exécute avant la validation typée stricte.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.transform.normalisation import (
    hacher_email,
    nettoyer_chaine,
    normaliser_devise,
    normaliser_email,
    normaliser_texte_optionnel,
    parse_date,
    parse_decimal,
    parse_quantite,
)

SourceId = Literal["SRC-POS-01", "SRC-SHOP-02", "SRC-WEB-03"]
Devise = Literal["EUR", "USD", "GBP", "XOF"]
CategorieProduit = Literal["Accessoires", "Vêtements", "Maison", "Papeterie", "Électronique"]


class ModeleStrict(BaseModel):
    """Base commune : champs stricts, pas de champ supplémentaire, bords nettoyés."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )


class ClientNormalise(ModeleStrict):
    """Client normalisé (référentiel, futur SCD2)."""

    customer_key: str = Field(min_length=3, max_length=20, pattern=r"^CUS-\d{4}$")
    name: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=100)
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    hashed_email: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("customer_key", mode="before")
    @classmethod
    def normaliser_cle(cls, valeur: Any) -> str:
        return nettoyer_chaine(valeur)

    @field_validator("name", "country", mode="before")
    @classmethod
    def normaliser_texte(cls, valeur: Any) -> str | None:
        return normaliser_texte_optionnel(valeur)

    @field_validator("email", mode="before")
    @classmethod
    def normaliser_courriel(cls, valeur: Any) -> str | None:
        return normaliser_email(valeur)

    @field_validator("hashed_email", mode="before")
    @classmethod
    def normaliser_empreinte(cls, valeur: Any) -> str | None:
        texte = nettoyer_chaine(valeur).lower()
        return texte or None

    @model_validator(mode="after")
    def calculer_empreinte(self) -> ClientNormalise:
        if self.email and not self.hashed_email:
            self.hashed_email = hacher_email(self.email)
        return self


class ProduitNormalise(ModeleStrict):
    """Produit normalisé (référentiel, futur SCD2)."""

    product_key: str = Field(min_length=3, max_length=20, pattern=r"^PRD-\d{2}$")
    name: str | None = Field(default=None, max_length=200)
    category: CategorieProduit | None = None
    default_unit_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)

    @field_validator("product_key", mode="before")
    @classmethod
    def normaliser_cle(cls, valeur: Any) -> str:
        return nettoyer_chaine(valeur)

    @field_validator("name", mode="before")
    @classmethod
    def normaliser_nom(cls, valeur: Any) -> str | None:
        return normaliser_texte_optionnel(valeur)

    @field_validator("category", mode="before")
    @classmethod
    def normaliser_categorie(cls, valeur: Any) -> str | None:
        return normaliser_texte_optionnel(valeur)

    @field_validator("default_unit_price", mode="before")
    @classmethod
    def normaliser_prix(cls, valeur: Any) -> Decimal | None:
        if valeur is None:
            return None
        if isinstance(valeur, str) and not nettoyer_chaine(valeur):
            return None
        nombre = parse_decimal(valeur)
        if nombre is None:
            raise ValueError("Prix unitaire invalide")
        return nombre


class SaleNormalise(ModeleStrict):
    """Vente normalisée et typée, avec montant calculé."""

    transaction_id: str = Field(min_length=1, max_length=50, pattern=r"^TXN-\d{4}-\d{6}$")
    source_id: SourceId
    sale_date: date
    quantity: int = Field(gt=0, le=1_000_000)
    unit_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=14, decimal_places=2)
    currency: Devise
    customer_key: str = Field(min_length=3, max_length=20, pattern=r"^CUS-\d{4}$")
    product_key: str = Field(min_length=3, max_length=20, pattern=r"^PRD-\d{2}$")
    customer_name: str | None = Field(default=None, max_length=200)
    customer_country: str | None = Field(default=None, max_length=100)
    product_name: str | None = Field(default=None, max_length=200)
    product_category: CategorieProduit | None = None

    @field_validator("transaction_id", "customer_key", "product_key", mode="before")
    @classmethod
    def normaliser_identifiant(cls, valeur: Any) -> str:
        return nettoyer_chaine(valeur)

    @field_validator("source_id", mode="before")
    @classmethod
    def normaliser_source(cls, valeur: Any) -> str:
        return nettoyer_chaine(valeur)

    @field_validator("sale_date", mode="before")
    @classmethod
    def normaliser_date(cls, valeur: Any) -> date:
        if isinstance(valeur, date):
            return valeur
        date_valide = parse_date(valeur)
        if date_valide is None:
            raise ValueError(f"Date invalide : {valeur!r}")
        return date_valide

    @field_validator("quantity", mode="before")
    @classmethod
    def normaliser_quantite(cls, valeur: Any) -> int:
        if isinstance(valeur, bool):
            raise ValueError("Quantité invalide")
        quantite = parse_quantite(valeur)
        if quantite is None:
            raise ValueError(f"Quantité invalide : {valeur!r}")
        return quantite

    @field_validator("unit_price", mode="before")
    @classmethod
    def normaliser_prix(cls, valeur: Any) -> Decimal:
        nombre = parse_decimal(valeur)
        if nombre is None:
            raise ValueError(f"Prix unitaire invalide : {valeur!r}")
        return nombre

    @field_validator("currency", mode="before")
    @classmethod
    def normaliser_currency(cls, valeur: Any) -> str:
        return normaliser_devise(valeur)

    @field_validator("customer_name", "customer_country", "product_name", mode="before")
    @classmethod
    def normaliser_textes(cls, valeur: Any) -> str | None:
        return normaliser_texte_optionnel(valeur)

    @field_validator("product_category", mode="before")
    @classmethod
    def normaliser_categorie(cls, valeur: Any) -> str | None:
        return normaliser_texte_optionnel(valeur)

    @model_validator(mode="after")
    def calculer_montant(self) -> SaleNormalise:
        montant = (Decimal(self.quantity) * self.unit_price).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        self.amount = montant
        return self
