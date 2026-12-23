# Jeu de démonstration — ventes d'une PME

Deux fichiers, générés par `scripts/generate_demo_data.py` (graine fixe
`20261222`, donc reproductibles à l'identique) :

| Fichier | Lignes | Rôle |
| --- | ---: | --- |
| `sales_dirty.csv` | 1 000 | Entrée brute, défauts volontaires |
| `sales_clean.csv` | 890 | Sortie attendue après nettoyage et règles qualité |

Le script d'audit `scripts/audit_demo_data.py` applique les règles sur le
fichier brut, imprime le tableau ci-dessous et vérifie que `sales_clean.csv`
correspond exactement.

## Défauts volontaires

Chaque ligne porte **au plus un défaut**, sauf les doublons qui recopient une
ligne saine à l'identique (même `transaction_id`). Les comptes sont donc
disjoints et vérifiables.

| # | Défaut | Sévérité | Lignes | Exemple |
| --- | --- | --- | ---: | --- |
| 1 | Doublon (même `transaction_id`, ligne identique) | avertissement | 27 | `TXN-2026-000042` présent deux fois |
| 2 | `sale_date` vide | critique | 15 | `""` |
| 3 | `sale_date` invalide (impossible à analyser) | critique | 12 | `2026-13-45`, `31/02/2026`, `not-a-date` |
| 4 | `quantity` nulle | critique | 8 | `0` |
| 5 | `quantity` négative | critique | 10 | `-4` |
| 6 | `unit_price` négatif | critique | 6 | `-12.40` |
| 7 | Devise inconnue (hors référentiel) | critique | 14 | `XYZ`, `EURO`, `DOLLAR`, `CAD`, `€` |
| 8 | Client inconnu (`customer_key` hors référentiel) | critique | 18 | `CUS-9107` |
| 9 | Format de date non ISO (JJ/MM/AAAA) | avertissement | 70 | `04/07/2026` |
| 10 | Devise non normalisée (minuscules) | avertissement | 40 | `eur` |

Totaux : 1 000 lignes brutes = 780 lignes saines + 193 lignes portant un défaut
critique ou d'avertissement + 27 doublons.

Bilan qualité attendu :

- 27 doublons écartés (la première occurrence est conservée) ;
- 83 lignes rejetées (défauts critiques 2 à 8 : 15 + 12 + 8 + 10 + 6 + 14 + 18) ;
- 890 lignes acceptées, dont 110 normalisées sans rejet (formats 9 et 10).

## Normalisations appliquées au fichier propre

| Colonne | Normalisation |
| --- | --- |
| `sale_date` | JJ/MM/AAAA → `AAAA-MM-JJ` (ISO 8601) |
| `currency` | `strip()` + majuscules (`eur` → `EUR`) |
| `quantity` | entier positif |
| `unit_price` | décimal à deux chiffres |

## Référentiels utilisés

- **Devises connues** : `EUR`, `USD`, `GBP`, `XOF`.
- **Clients connus** : `CUS-0001` à `CUS-0040`.
- **Produits connus** : `PRD-01` à `PRD-12`.
- **Sources** : `SRC-POS-01`, `SRC-SHOP-02`, `SRC-WEB-03`.

## Régénérer

```bash
python scripts/generate_demo_data.py
python scripts/audit_demo_data.py
```

Le second script échoue (code de sortie 1) si un fichier ne correspond plus aux
règles documentées ci-dessus.
