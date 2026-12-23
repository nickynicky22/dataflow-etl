# Dictionnaire de données — ventes consolidées

Ce document décrit la source de démonstration et la cible visée par le
pipeline. Il sert de référence pour les contrats de données (F14) et les règles
qualité (F06).

## 1. Source de démonstration

| Élément | Valeur |
| --- | --- |
| Fichier | `data/demo/sales_dirty.csv` |
| Encodage | UTF-8, séparateur `,`, en-tête présent, fins de ligne LF |
| Volume | 1 000 lignes de ventes (janvier à novembre 2026) |
| Origine | Trois systèmes de caisse / boutique / site web simulés |
| Format de date source | Mélangé : ISO 8601 et JJ/MM/AAAA |
| Fichier de référence | `data/demo/sales_clean.csv` (890 lignes attendues) |

Les données sont entièrement fictives. Aucune donnée personnelle réelle n'est
utilisée ; un e-mail client serait haché (voir schéma cible).

## 2. Cas métier

Une PME vend des accessoires, vêtements, articles maison, papeterie et
électronique sur trois canaux. Chaque canal exporte un fichier de ventes avec
ses propres conventions. Le besoin : obtenir une table de ventes unique,
fiable, où chaque ligne est contrôlée, chaque rejet est motivé et chaque
montant peut être rattaché à sa ligne d'origine. Le résultat alimente les
tableaux de bord de l'entreprise et, à terme, la base de StockMind-AI.

## 3. Colonnes du fichier source

| Colonne | Type attendu | Obligatoire | Description | Règle qualité |
| --- | --- | --- | --- | --- |
| `transaction_id` | string `TXN-2026-######` | oui | Identifiant de la transaction dans le système source | unicité par `source_id` |
| `source_id` | string `SRC-*` | oui | Système émetteur | domaine : `SRC-POS-01`, `SRC-SHOP-02`, `SRC-WEB-03` |
| `sale_date` | date (ISO 8601 après normalisation) | oui | Date de la vente | format : ISO 8601 ; validité calendaire |
| `quantity` | entier | oui | Quantité vendue | domaine : entier > 0 |
| `unit_price` | décimal (2 chiffres) | oui | Prix unitaire | domaine : >= 0 |
| `currency` | string ISO 4217 | oui | Devise du prix | domaine : `EUR`, `USD`, `GBP`, `XOF` ; normalisation majuscules |
| `customer_key` | string `CUS-####` | oui | Clé métier du client | référence : référentiel clients `CUS-0001`…`CUS-0040` |
| `product_key` | string `PRD-##` | oui | Clé métier du produit | référence : référentiel produits `PRD-01`…`PRD-12` |
| `customer_name` | string | non | Nom du client (affichage) | complétude recommandée |
| `customer_country` | string | non | Pays du client | complétude recommandée |
| `product_name` | string | non | Libellé du produit | complétude recommandée |
| `product_category` | string | non | Catégorie produit | domaine : Accessoires, Vêtements, Maison, Papeterie, Électronique |

## 4. Colonnes calculées (transformation, semaine 2)

| Colonne | Formule | Remarque |
| --- | --- | --- |
| `amount` | `quantity × unit_price` | Arrondi à 2 décimales, dans la devise d'origine |
| `hashed_customer_email` | SHA-256 | Aucune donnée personnelle en clair dans la base |

## 5. Règles qualité appliquées

| Code | Règle | Type | Sévérité | Effet |
| --- | --- | --- | --- | --- |
| Q1 | `transaction_id` renseigné et unique | obligatoire + unicité | critique | doublon écarté |
| Q2 | `sale_date` renseignée | obligatoire | critique | rejet |
| Q3 | `sale_date` analysable et réelle | format + validité | critique | rejet |
| Q4 | `quantity` entier strictement positif | domaine | critique | rejet |
| Q5 | `unit_price` positif ou nul | domaine | critique | rejet |
| Q6 | `currency` dans le référentiel | domaine | critique | rejet |
| Q7 | `customer_key` présent dans le référentiel | référence | critique | rejet |
| Q8 | `product_key` présent dans le référentiel | référence | critique | rejet |
| Q9 | Format de date non ISO | format | avertissement | normalisé, ligne conservée |
| Q10 | Devise non normalisée (casse, espaces) | format | avertissement | normalisé, ligne conservée |

Chaque ligne non conforme est conservée avec son motif lisible
(`rejected_records.reason`), conformément à l'objectif « 100 % des lignes non
conformes conservées avec motif ».

## 6. Clés métier

| Table cible | Clé métier | Unicité |
| --- | --- | --- |
| `sales` | `source_id` + `transaction_id` | contrainte unique en base |
| `customers` | `customer_key` | SCD2 : `is_current` + `valid_from`/`valid_to` |
| `products` | `product_key` | SCD2 : `is_current` + `valid_from`/`valid_to` |
| `data_sources` | `name` | unique |

L'identifiant technique des ventes est un `id` surrogate ; la clé métier sert
à l'idempotence (même clé + même checksum = aucun rechargement).

## 7. Cible `sales` (schéma prévu, semaine 1)

| Colonne | Type PostgreSQL | Notes |
| --- | --- | --- |
| `id` | `bigserial` | clé primaire |
| `business_key` | `text` | `source_id + ':' + transaction_id` |
| `source_id` | `text` | référence `data_sources` |
| `run_id` | `bigint` | référence `pipeline_runs` (lignée) |
| `sale_date` | `date` | index |
| `quantity` | `integer` | > 0 |
| `unit_price` | `numeric(12,2)` | >= 0 |
| `amount` | `numeric(14,2)` | calculé |
| `currency` | `char(3)` | ISO 4217 |
| `customer_key` | `text` | index |
| `product_key` | `text` | index |
| `loaded_at` | `timestamptz` | UTC, défaut `now()` |

Index obligatoires : `sales(business_key)` unique, `sales(sale_date)`,
`sales(customer_key)`, `sales(product_key)`, `sales(run_id)`.

## 8. Volumétrie et performance visée

- 100 000 lignes CSV en ≤ 60 s (mesuré et publié en V2, `docs/performance.md`).
- Chargement par lots de 5 000 lignes, une transaction par lot.
- Jeu de démonstration : 1 000 lignes, exécution instantanée.
