"""Historisation SCD2 des référentiels clients et produits.

Une ligne courante unique par clé métier : la contrainte partielle
``uq_*_current_key`` de la base le garantit. Lors d'un changement d'attribut,
l'ancienne version est fermée (``is_current = false``, ``valid_to`` renseigné)
puis une nouvelle version est créée avec un numéro incrémenté.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, Product


class HorlogeSCD2:
    """Horloge UTC strictement croissante pour les dates de validité."""

    def __init__(self) -> None:
        self._dernier: datetime | None = None

    def maintenant(self) -> datetime:
        """Renvoie un instant UTC strictement postérieur au précédent."""
        instant = datetime.now(UTC)
        if self._dernier is not None and instant <= self._dernier:
            instant = self._dernier + timedelta(microseconds=1)
        self._dernier = instant
        return instant


@dataclass(frozen=True)
class AttributsClient:
    """Attributs historisés d'un client."""

    name: str | None
    country: str | None
    hashed_email: str | None


@dataclass(frozen=True)
class AttributsProduit:
    """Attributs historisés d'un produit."""

    name: str | None
    category: str | None
    default_unit_price: Decimal | None


def _texte(valeur: Any) -> str | None:
    if valeur is None:
        return None
    texte = str(valeur).strip()
    return texte or None


def _decimal(valeur: Any) -> Decimal | None:
    if valeur is None:
        return None
    if isinstance(valeur, str) and not valeur.strip():
        return None
    try:
        return Decimal(str(valeur).strip()).quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError(f"Prix invalide : {valeur!r}") from exc


def _extraire_client(payload: dict[str, Any]) -> tuple[str, AttributsClient]:
    brut = payload.get("client")
    if isinstance(brut, dict):
        cle = _texte(brut.get("customer_key"))
        nom = _texte(brut.get("name"))
        pays = _texte(brut.get("country"))
        empreinte = _texte(brut.get("hashed_email"))
    else:
        cle = _texte(payload.get("customer_key"))
        nom = _texte(payload.get("customer_name"))
        pays = _texte(payload.get("customer_country"))
        empreinte = _texte(payload.get("hashed_email"))
    if cle is None:
        raise ValueError("customer_key manquante dans la ligne stagée")
    return cle, AttributsClient(name=nom, country=pays, hashed_email=empreinte)


def _extraire_produit(payload: dict[str, Any]) -> tuple[str, AttributsProduit]:
    brut = payload.get("product")
    if isinstance(brut, dict):
        cle = _texte(brut.get("product_key"))
        nom = _texte(brut.get("name"))
        categorie = _texte(brut.get("category"))
        prix = _decimal(brut.get("default_unit_price"))
    else:
        cle = _texte(payload.get("product_key"))
        nom = _texte(payload.get("product_name"))
        categorie = _texte(payload.get("product_category"))
        prix = _decimal(payload.get("default_unit_price"))
    if cle is None:
        raise ValueError("product_key manquante dans la ligne stagée")
    return cle, AttributsProduit(name=nom, category=categorie, default_unit_price=prix)


class GestionnaireSCD2:
    """Applique les changements clients et produits version par version."""

    def __init__(self, session: Session, horloge: HorlogeSCD2) -> None:
        self.session = session
        self.horloge = horloge
        self._clients: dict[str, Customer | None] = {}
        self._produits: dict[str, Product | None] = {}

    def reinitialiser_cache(self) -> None:
        """Vide le cache après un rollback pour relire l'état réel en base."""
        self._clients.clear()
        self._produits.clear()

    def client_courant(self, cle: str) -> Customer | None:
        """Renvoie la version courante d'un client, avec cache."""
        if cle not in self._clients:
            self._clients[cle] = self.session.scalar(
                select(Customer).where(
                    Customer.customer_key == cle,
                    Customer.is_current.is_(True),
                )
            )
        return self._clients[cle]

    def produit_courant(self, cle: str) -> Product | None:
        """Renvoie la version courante d'un produit, avec cache."""
        if cle not in self._produits:
            self._produits[cle] = self.session.scalar(
                select(Product).where(
                    Product.product_key == cle,
                    Product.is_current.is_(True),
                )
            )
        return self._produits[cle]

    def appliquer_client(self, payload: dict[str, Any]) -> bool:
        """Applique un client normalisé. Renvoie True si une version est créée."""
        cle, attributs = _extraire_client(payload)
        courant = self.client_courant(cle)
        if courant is None:
            instant = self.horloge.maintenant()
            nouveau = Customer(
                customer_key=cle,
                name=attributs.name,
                country=attributs.country,
                hashed_email=attributs.hashed_email,
                version=1,
                is_current=True,
                valid_from=instant,
                valid_to=None,
            )
            self.session.add(nouveau)
            self.session.flush()
            self._clients[cle] = nouveau
            return True
        if (courant.name, courant.country, courant.hashed_email) == (
            attributs.name,
            attributs.country,
            attributs.hashed_email,
        ):
            return False
        prochaine_version = courant.version + 1
        instant = self.horloge.maintenant()
        courant.is_current = False
        courant.valid_to = instant
        # Flush explicite : la contrainte partielle impose de fermer avant d'ouvrir.
        self.session.flush()
        nouveau = Customer(
            customer_key=cle,
            name=attributs.name,
            country=attributs.country,
            hashed_email=attributs.hashed_email,
            version=prochaine_version,
            is_current=True,
            valid_from=instant,
            valid_to=None,
        )
        self.session.add(nouveau)
        self.session.flush()
        self._clients[cle] = nouveau
        return True

    def appliquer_produit(self, payload: dict[str, Any]) -> bool:
        """Applique un produit normalisé. Renvoie True si une version est créée."""
        cle, attributs = _extraire_produit(payload)
        courant = self.produit_courant(cle)
        if courant is None:
            instant = self.horloge.maintenant()
            nouveau = Product(
                product_key=cle,
                name=attributs.name,
                category=attributs.category,
                default_unit_price=attributs.default_unit_price,
                version=1,
                is_current=True,
                valid_from=instant,
                valid_to=None,
            )
            self.session.add(nouveau)
            self.session.flush()
            self._produits[cle] = nouveau
            return True
        if (courant.name, courant.category, courant.default_unit_price) == (
            attributs.name,
            attributs.category,
            attributs.default_unit_price,
        ):
            return False
        prochaine_version = courant.version + 1
        instant = self.horloge.maintenant()
        courant.is_current = False
        courant.valid_to = instant
        self.session.flush()
        nouveau = Product(
            product_key=cle,
            name=attributs.name,
            category=attributs.category,
            default_unit_price=attributs.default_unit_price,
            version=prochaine_version,
            is_current=True,
            valid_from=instant,
            valid_to=None,
        )
        self.session.add(nouveau)
        self.session.flush()
        self._produits[cle] = nouveau
        return True
