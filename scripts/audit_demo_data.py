"""Audite sales_dirty.csv et affiche le nombre de lignes par défaut.

Le script applique les règles qualité attendues (F06 du cahier des charges)
et compare son bilan au fichier propre sales_clean.csv.

Usage :
    python scripts/audit_demo_data.py
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
DOSSIER_DEMO = RACINE / "data" / "demo"

DEVISES_CONNUES = {"EUR", "USD", "GBP", "XOF"}
CLIENTS_CONNUS = {f"CUS-{numero:04d}" for numero in range(1, 41)}
FORMATS_DATE = ("%Y-%m-%d", "%d/%m/%Y")

CRITIQUES = (
    "date_vide",
    "date_invalide",
    "quantite_nulle",
    "quantite_negative",
    "prix_negatif",
    "devise_inconnue",
    "client_inconnu",
)


def lire_demo(chemin: Path) -> pd.DataFrame:
    """Lit un CSV de démonstration en conservant les chaînes vides."""
    return pd.read_csv(chemin, dtype=str, keep_default_na=False, encoding="utf-8")


def analyser_date(valeur: str) -> tuple[bool, bool]:
    """Renvoie (date valide, format français JJ/MM/AAAA)."""
    for format_date in FORMATS_DATE:
        try:
            datetime.strptime(valeur, format_date)
        except ValueError:
            continue
        return True, format_date == "%d/%m/%Y"
    return False, False


def evaluer(df: pd.DataFrame) -> dict[str, pd.Series]:
    """Renvoie un masque booléen par défaut détecté."""
    dates = df["sale_date"].str.strip()
    analyses = [analyser_date(valeur) for valeur in dates]
    date_valide = pd.Series([valide for valide, _ in analyses], index=df.index)
    format_fr = pd.Series([fr for _, fr in analyses], index=df.index)
    devise = df["currency"]
    quantite = pd.to_numeric(df["quantity"], errors="coerce")
    prix = pd.to_numeric(df["unit_price"], errors="coerce")

    return {
        "doublon": df.duplicated(subset=["transaction_id"], keep="first"),
        "date_vide": dates.eq(""),
        "date_invalide": ~date_valide & dates.ne(""),
        "format_date_jour_mois": format_fr,
        "quantite_nulle": quantite.eq(0),
        "quantite_negative": quantite.lt(0),
        "prix_negatif": prix.lt(0),
        "devise_inconnue": ~devise.str.strip().str.upper().isin(DEVISES_CONNUES),
        "devise_non_normalisee": devise.map(lambda v: v != v.strip().upper()),
        "client_inconnu": ~df["customer_key"].str.strip().isin(CLIENTS_CONNUS),
    }


def main() -> int:
    """Affiche le bilan des défauts et contrôle le fichier propre."""
    brut = lire_demo(DOSSIER_DEMO / "sales_dirty.csv")
    propre = lire_demo(DOSSIER_DEMO / "sales_clean.csv")
    masques = evaluer(brut)

    rejet = pd.Series(False, index=brut.index)
    for nom in CRITIQUES:
        rejet = rejet | masques[nom]
    doublons = masques["doublon"]
    retenues = ~rejet & ~doublons

    print("| Défaut | Sévérité | Lignes |")
    print("| --- | --- | ---: |")
    for nom, masque in masques.items():
        severite = "critique" if nom in CRITIQUES else "avertissement"
        print(f"| {nom} | {severite} | {int(masque.sum())} |")
    print()
    print(f"Lignes brutes            : {len(brut)}")
    print(f"Doublons écartés         : {int(doublons.sum())}")
    print(f"Lignes rejetées (uniques): {int(rejet.sum())}")
    print(f"Lignes acceptées         : {int(retenues.sum())}")
    print(f"Fichier propre attendu   : {len(propre)} lignes")

    if len(propre) != int(retenues.sum()):
        print("ERREUR : sales_clean.csv ne correspond pas aux règles qualité.")
        return 1
    controles = {
        "transaction_id unique": bool(propre["transaction_id"].is_unique),
        "dates ISO valides": all(analyser_date(v) == (True, False) for v in propre["sale_date"]),
        "clients connus": bool(propre["customer_key"].isin(CLIENTS_CONNUS).all()),
        "devises connues": bool(propre["currency"].isin(DEVISES_CONNUES).all()),
        "quantités positives": bool(pd.to_numeric(propre["quantity"]).gt(0).all()),
        "prix positifs ou nuls": bool(pd.to_numeric(propre["unit_price"]).ge(0).all()),
    }
    for nom, ok in controles.items():
        print(f"  contrôle {nom} : {'OK' if ok else 'ÉCHEC'}")
    if not all(controles.values()):
        return 1
    print("Contrôles du fichier propre : OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
