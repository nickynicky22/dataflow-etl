"""Génère le jeu de démonstration sales_dirty.csv et le fichier propre attendu.

Le générateur est déterministe (graine fixe) : relancer le script reproduit
exactement les mêmes fichiers. Les défauts sont volontaires, disjoints et
documentés dans data/demo/README.md.

Usage :
    python scripts/generate_demo_data.py
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass
from pathlib import Path

GRAINE = 20261222
RACINE = Path(__file__).resolve().parents[1]
DOSSIER_SORTIE = RACINE / "data" / "demo"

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

SOURCES = ["SRC-POS-01", "SRC-SHOP-02", "SRC-WEB-03"]
DEVISES_CONNUES = ["EUR", "USD", "GBP", "XOF"]
DEVISES_INCONNUES = ["XYZ", "EURO", "DOLLAR", "CAD", "€"]

# 40 clients de référence : la clé métier est customer_key.
CLIENTS: list[tuple[str, str, str]] = [
    ("CUS-0001", "Awa Diallo", "Sénégal"),
    ("CUS-0002", "Bruno Lefèvre", "France"),
    ("CUS-0003", "Chantal Kpodar", "Togo"),
    ("CUS-0004", "David Houngbédji", "Bénin"),
    ("CUS-0005", "Estelle Nkodo", "France"),
    ("CUS-0006", "Fatou Traoré", "Mali"),
    ("CUS-0007", "Gaston Amoussou", "Bénin"),
    ("CUS-0008", "Hélène Moreau", "France"),
    ("CUS-0009", "Ibrahim Souley", "Niger"),
    ("CUS-0010", "Joséphine Adjovi", "Bénin"),
    ("CUS-0011", "Karim Bello", "Niger"),
    ("CUS-0012", "Léa Bertrand", "France"),
    ("CUS-0013", "Moussa Konaté", "Mali"),
    ("CUS-0014", "Nadège Zinsou", "Bénin"),
    ("CUS-0015", "Olivier Dupont", "France"),
    ("CUS-0016", "Pauline Kouassi", "Côte d'Ivoire"),
    ("CUS-0017", "Quentin Girard", "France"),
    ("CUS-0018", "Rachelle Agbodjan", "Togo"),
    ("CUS-0019", "Samuel Obama", "Côte d'Ivoire"),
    ("CUS-0020", "Tania Sossou", "Bénin"),
    ("CUS-0021", "Ulysse Marchand", "France"),
    ("CUS-0022", "Victoire Hounkpatin", "Bénin"),
    ("CUS-0023", "Wilfried Gnonlonfoun", "Bénin"),
    ("CUS-0024", "Ximena Ramos", "France"),
    ("CUS-0025", "Yacouba Cissé", "Mali"),
    ("CUS-0026", "Zoé Perrin", "France"),
    ("CUS-0027", "Amadou Bâ", "Sénégal"),
    ("CUS-0028", "Bérénice Tchibozu", "Togo"),
    ("CUS-0029", "Cédric Villeneuve", "France"),
    ("CUS-0030", "Djamila Ouedraogo", "Niger"),
    ("CUS-0031", "Émile Rousseau", "France"),
    ("CUS-0032", "Fatima Alassane", "Niger"),
    ("CUS-0033", "Gisèle Ahouandjinou", "Bénin"),
    ("CUS-0034", "Hervé Legrand", "France"),
    ("CUS-0035", "Inès Kouadio", "Côte d'Ivoire"),
    ("CUS-0036", "Jules Bocquet", "France"),
    ("CUS-0037", "Kadidja Soumana", "Niger"),
    ("CUS-0038", "Laurent Mercier", "France"),
    ("CUS-0039", "Mariam Diarra", "Mali"),
    ("CUS-0040", "Nicolas Fabre", "France"),
]

# 12 produits de référence : la clé métier est product_key.
PRODUITS: list[tuple[str, str, str, float]] = [
    ("PRD-01", "Sac en coton bio", "Accessoires", 12.50),
    ("PRD-02", "T-shirt coton épais", "Vêtements", 18.00),
    ("PRD-03", "Bouteille inox 750 ml", "Maison", 24.90),
    ("PRD-04", "Carnet A5 recyclé", "Papeterie", 6.50),
    ("PRD-05", "Casque audio filaire", "Électronique", 39.90),
    ("PRD-06", "Chargeur USB-C 65 W", "Électronique", 29.50),
    ("PRD-07", "Tote bag lin", "Accessoires", 15.75),
    ("PRD-08", "Mug céramique 350 ml", "Maison", 9.90),
    ("PRD-09", "Sweat col rond", "Vêtements", 42.00),
    ("PRD-10", "Agenda semaine 2027", "Papeterie", 11.20),
    ("PRD-11", "Enceinte Bluetooth", "Électronique", 54.00),
    ("PRD-12", "Set de 3 torchons", "Maison", 8.40),
]

# Volumes par défaut des défauts (voir data/demo/README.md).
# Chaque ligne porte au plus un défaut, sauf les doublons qui dupliquent une
# ligne saine à l'identique.
VOLUMES = {
    "lignes_saines": 780,
    "format_date_jour_mois": 70,
    "devise_minuscule": 40,
    "date_vide": 15,
    "date_invalide": 12,
    "quantite_nulle": 8,
    "quantite_negative": 10,
    "prix_negatif": 6,
    "devise_inconnue": 14,
    "client_inconnu": 18,
    "doublons": 27,
}

DATES_INVALIDES = [
    "2026-13-45",
    "31/02/2026",
    "2026-00-10",
    "15/15/2026",
    "2026-04-31",
    "not-a-date",
]


@dataclass
class Ligne:
    """Ligne de vente brute et son statut qualité attendu."""

    valeurs: dict[str, str]
    critique: bool
    est_copie: bool = False


def _date_iso(rng: random.Random) -> str:
    """Date de vente aléatoire en 2026, au format ISO."""
    return f"2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}"


def _date_fr(iso: str) -> str:
    """Convertit une date ISO en JJ/MM/AAAA."""
    annee, mois, jour = iso.split("-")
    return f"{jour}/{mois}/{annee}"


def _prix_unitaire(rng: random.Random, base: float) -> float:
    """Prix réaliste : prix catalogue ajusté de -5 % à +8 %."""
    variation = rng.uniform(0.95, 1.08)
    return round(base * variation, 2)


def _vente_saine(rng: random.Random, numero: int) -> Ligne:
    client_key, client_nom, client_pays = rng.choice(CLIENTS)
    produit_key, produit_nom, categorie, prix_base = rng.choice(PRODUITS)
    valeurs = {
        "transaction_id": f"TXN-2026-{numero:06d}",
        "source_id": rng.choice(SOURCES),
        "sale_date": _date_iso(rng),
        "quantity": str(rng.randint(1, 24)),
        "unit_price": f"{_prix_unitaire(rng, prix_base):.2f}",
        "currency": rng.choice(DEVISES_CONNUES),
        "customer_key": client_key,
        "product_key": produit_key,
        "customer_name": client_nom,
        "customer_country": client_pays,
        "product_name": produit_nom,
        "product_category": categorie,
    }
    return Ligne(valeurs=valeurs, critique=False)


def _appliquer_defaut(rng: random.Random, ligne: Ligne, defaut: str) -> Ligne:
    """Applique un défaut volontaire à une ligne saine."""
    v = ligne.valeurs
    if defaut == "format_date_jour_mois":
        v["sale_date"] = _date_fr(v["sale_date"])
    elif defaut == "devise_minuscule":
        v["currency"] = v["currency"].lower()
    elif defaut == "date_vide":
        v["sale_date"] = ""
        ligne.critique = True
    elif defaut == "date_invalide":
        v["sale_date"] = rng.choice(DATES_INVALIDES)
        ligne.critique = True
    elif defaut == "quantite_nulle":
        v["quantity"] = "0"
        ligne.critique = True
    elif defaut == "quantite_negative":
        v["quantity"] = str(-rng.randint(1, 9))
        ligne.critique = True
    elif defaut == "prix_negatif":
        v["unit_price"] = f"{rng.uniform(-45.0, -3.0):.2f}"
        ligne.critique = True
    elif defaut == "devise_inconnue":
        v["currency"] = rng.choice(DEVISES_INCONNUES)
        ligne.critique = True
    elif defaut == "client_inconnu":
        v["customer_key"] = f"CUS-9{rng.randint(100, 199):03d}"
        v["customer_name"] = "Client non référencé"
        ligne.critique = True
    else:  # pragma: no cover - garde-fou
        raise ValueError(f"Défaut inconnu : {defaut}")
    return ligne


def construire_lignes() -> list[Ligne]:
    """Construit les 1 000 lignes brutes, défauts inclus."""
    rng = random.Random(GRAINE)
    lignes: list[Ligne] = []
    numero = 1

    def ajouter(defaut: str | None) -> Ligne:
        nonlocal numero
        ligne = _vente_saine(rng, numero)
        numero += 1
        if defaut is not None:
            _appliquer_defaut(rng, ligne, defaut)
        lignes.append(ligne)
        return ligne

    saines = [ajouter(None) for _ in range(VOLUMES["lignes_saines"])]
    for _ in range(VOLUMES["format_date_jour_mois"]):
        ajouter("format_date_jour_mois")
    for _ in range(VOLUMES["devise_minuscule"]):
        ajouter("devise_minuscule")
    for _ in range(VOLUMES["date_vide"]):
        ajouter("date_vide")
    for _ in range(VOLUMES["date_invalide"]):
        ajouter("date_invalide")
    for _ in range(VOLUMES["quantite_nulle"]):
        ajouter("quantite_nulle")
    for _ in range(VOLUMES["quantite_negative"]):
        ajouter("quantite_negative")
    for _ in range(VOLUMES["prix_negatif"]):
        ajouter("prix_negatif")
    for _ in range(VOLUMES["devise_inconnue"]):
        ajouter("devise_inconnue")
    for _ in range(VOLUMES["client_inconnu"]):
        ajouter("client_inconnu")

    # Doublons : copie exacte d'une ligne saine, même transaction_id.
    for _ in range(VOLUMES["doublons"]):
        original = rng.choice(saines)
        lignes.append(Ligne(valeurs=dict(original.valeurs), critique=False, est_copie=True))

    rng.shuffle(lignes)
    return lignes


def normaliser(ligne: Ligne) -> dict[str, str]:
    """Valeurs attendues après transformation, pour le fichier propre."""
    valeurs = dict(ligne.valeurs)
    date = valeurs["sale_date"].strip()
    if "/" in date:
        jour, mois, annee = date.split("/")
        date = f"{annee}-{mois}-{jour}"
    valeurs["sale_date"] = date
    valeurs["currency"] = valeurs["currency"].strip().upper()
    valeurs["quantity"] = str(int(valeurs["quantity"]))
    valeurs["unit_price"] = f"{float(valeurs['unit_price']):.2f}"
    return valeurs


def ecrire_csv(chemin: Path, lignes: list[dict[str, str]]) -> None:
    """Écrit un CSV UTF-8 avec des fins de ligne LF stables."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with chemin.open("w", encoding="utf-8", newline="") as fichier:
        writer = csv.DictWriter(fichier, fieldnames=COLONNES, lineterminator="\n")
        writer.writeheader()
        writer.writerows(lignes)


def main() -> None:
    """Écrit sales_dirty.csv et sales_clean.csv."""
    lignes = construire_lignes()
    ecrire_csv(DOSSIER_SORTIE / "sales_dirty.csv", [ligne.valeurs for ligne in lignes])
    propres = [normaliser(ligne) for ligne in lignes if not ligne.critique and not ligne.est_copie]
    ecrire_csv(DOSSIER_SORTIE / "sales_clean.csv", propres)
    print(f"sales_dirty.csv : {len(lignes)} lignes")
    print(f"sales_clean.csv : {len(propres)} lignes")


if __name__ == "__main__":
    main()
