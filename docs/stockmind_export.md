# Contrat d'export — StockMind-AI

DataFlow ETL produit chaque jour une photographie des données consolidées pour
le projet StockMind-AI. Le dossier est daté et contient quatre fichiers CSV
UTF-8 et un manifeste JSON. StockMind-AI lit ces fichiers ; il ne lit jamais la
base DataFlow.

Ce document est le contrat stable de l'export. Le numéro de version du format
est `format_version = 1` dans le manifeste. Tout changement de colonne ou de
règle doit incrémenter ce numéro et mettre ce document à jour.

## Emplacement et déclenchement

- Racine par défaut : `exports/stockmind/` (`DATAFLOW_STOCKMIND_EXPORT_DIR`).
- Dossier daté : `exports/stockmind/AAAA-MM-JJ/`, date UTC de fin du run.
- Déclenchement automatique : à la fin d'un run **planifié réussi**
  (`DATAFLOW_STOCKMIND_EXPORT_ENABLED=true` par défaut).
- Déclenchement manuel : `dataflow export-stockmind <run_id>`.
- Un run introuvable, non réussi ou sans date de fin est refusé : aucun fichier
  n'est écrit.
- Un export du même état de base produit les mêmes octets. Le dossier daté est
  remplacé en entier, jamais complété partiellement.
- L'export est en lecture seule sur la base DataFlow. Il n'écrit jamais dans la
  base, ni dans celle de StockMind-AI.

## Convention commune

- Encodage UTF-8 sans BOM, séparateur virgule, fin de ligne `\n`.
- Première ligne : en-tête. Les valeurs contenant une virgule, un guillemet ou
  un saut de ligne sont entourées de guillemets (RFC 4180).
- Les nombres décimaux utilisent le point et deux décimales (`12.50`).
- Les dates utilisent `AAAA-MM-JJ`. Les horodatages sont en ISO 8601 UTC.
- Une colonne texte peut être vide, mais la colonne reste présente.
- Chaque fichier est trié de façon stable par sa clé.

## `produits.csv`

Une ligne par **produit courant** du référentiel SCD2. Les versions anciennes ne
sont pas exportées.

| Colonne | Type | Règle |
| --- | --- | --- |
| `product_key` | texte | Clé métier `PRD-` suivi de 2 chiffres ; unique dans le fichier |
| `name` | texte | Nom du produit, peut être vide |
| `category` | texte | `Accessoires`, `Vêtements`, `Maison`, `Papeterie` ou `Électronique` ; peut être vide |
| `default_unit_price` | décimal | Prix par défaut ≥ 0, deux décimales ; vide si inconnu |

## `clients.csv`

Une ligne par **client courant** du référentiel SCD2. Aucune donnée directement
identifiante : ni nom de rue, ni e-mail en clair.

| Colonne | Type | Règle |
| --- | --- | --- |
| `customer_key` | texte | Clé métier `CUS-` suivi de 4 chiffres ; unique dans le fichier |
| `name` | texte | Nom du client, peut être vide |
| `country` | texte | Pays, peut être vide |

## `ventes.csv`

Une ligne par **vente consolidée**, identifiée par sa clé métier. Toutes les
ventes de la base sont exportées, pas seulement celles du run qui déclenche
l'export. Aucun doublon de `business_key`.

| Colonne | Type | Règle |
| --- | --- | --- |
| `business_key` | texte | `source_id:transaction_id` ; unique dans le fichier |
| `source_id` | texte | Source d'origine (`SRC-POS-01`, `SRC-SHOP-02`, `SRC-WEB-03`) |
| `sale_date` | date | Date de la vente, `AAAA-MM-JJ` |
| `quantity` | entier | Quantité > 0 |
| `unit_price` | décimal | Prix unitaire ≥ 0, deux décimales |
| `amount` | décimal | Montant de la ligne, deux décimales, égal à `quantity × unit_price` (arrondi au centime) |
| `currency` | texte | Code devise ISO sur 3 lettres (`EUR`, `USD`, `GBP`, `XOF`) |
| `customer_key` | texte | Clé du client, référence `clients.csv` |
| `product_key` | texte | Clé du produit, référence `produits.csv` |

## `synthese_produits.csv`

Une ligne par **produit ayant au moins une vente**, complétée par les produits
courants sans vente. Les totaux portent sur toutes les ventes exportées.

| Colonne | Type | Règle |
| --- | --- | --- |
| `product_key` | texte | Clé produit ; unique dans le fichier |
| `product_name` | texte | Nom courant ; vide si le produit n'est plus dans le référentiel |
| `product_category` | texte | Catégorie courante ; vide si inconnue |
| `sales_count` | entier | Nombre de ventes du produit |
| `total_quantity` | entier | Somme des quantités vendues |
| `amounts_by_currency` | texte | Montants par devise, format `EUR=1234.50｜GBP=987.00`, triés par devise ; vide si aucune vente |

Les montants ne sont jamais convertis entre devises. Un consommateur qui veut un
total unique doit choisir une devise ou appliquer son propre taux.

## `manifest.json`

Le manifeste est le point d'entrée. StockMind-AI doit le lire d'abord, vérifier
les empreintes, puis lire les fichiers dans l'ordre annoncé.

```json
{
  "format": "dataflow-stockmind",
  "format_version": 1,
  "date_export": "2026-12-27",
  "run_id": 126,
  "run_finished_at": "2026-12-27T15:18:50.518973+01:00",
  "encoding": "utf-8",
  "delimiter": ",",
  "fichiers": [
    {"nom": "produits.csv", "lignes": 12, "sha256": "…"},
    {"nom": "clients.csv", "lignes": 40, "sha256": "…"},
    {"nom": "ventes.csv", "lignes": 890, "sha256": "…"},
    {"nom": "synthese_produits.csv", "lignes": 12, "sha256": "…"}
  ],
  "total_lignes": 954
}
```

| Champ | Type | Règle |
| --- | --- | --- |
| `format` | texte | Toujours `dataflow-stockmind` |
| `format_version` | entier | Version du contrat ; actuellement `1` |
| `date_export` | date | Nom du dossier daté, date UTC de fin du run |
| `run_id` | entier | Run DataFlow qui a déclenché l'export |
| `run_finished_at` | horodatage | Fin du run, ISO 8601 avec fuseau |
| `encoding` | texte | Toujours `utf-8` |
| `delimiter` | texte | Toujours `,` |
| `fichiers` | liste | Un objet par fichier CSV : `nom`, `lignes`, `sha256` |
| `total_lignes` | entier | Somme des `lignes` des fichiers CSV |

`lignes` compte les **lignes de données**, sans la ligne d'en-tête. `sha256` est
l'empreinte des octets exacts du fichier. Le manifeste ne contient pas sa propre
empreinte.

## Contrôles attendus côté StockMind-AI

1. Lire `manifest.json` et refuser un `format` ou un `format_version` inconnu.
2. Pour chaque fichier annoncé, vérifier la présence et l'empreinte SHA-256.
3. Refuser un fichier absent, vide, ou dont l'empreinte diffère.
4. Charger produits et clients avant les ventes (clés de référence).
5. Ne pas supposer que `produits.csv` contient tous les `product_key` des
   ventes : une vente peut référencer un produit absent du référentiel courant.
   Dans ce cas, garder la vente et utiliser une fiche produit vide.
6. Traiter l'export comme une photographie : remplacer l'état précédent, ne pas
   fusionner les dossiers de dates différentes.
