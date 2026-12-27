# ADR 0005 — Chargement idempotent et historisation SCD2

## Statut

Accepté — semaine 3.

## Contexte

Les lignes valides sont dans `staged_records`. Il faut les charger vers le
modèle en étoile (`customers`, `products`, `sales`) sans doublon ni perte,
même après plusieurs relances ou plusieurs runs. Les référentiels clients et
produits doivent conserver l'historique des changements d'attributs (SCD2), et
le rapport du run doit indiquer ce qui a été chargé, inséré, mis à jour,
inchangé et versionné.

## Décision

1. **Clé métier et unicité en base** : la vente utilise
   `business_key = source_id + ':' + transaction_id`, déjà unique dans
   `sales`. L'idempotence s'appuie sur cette contrainte unique et sur une
   empreinte SHA-256 de la ligne normalisée (`sales.row_checksum`). Même clé
   métier + même empreinte = aucun rechargement (`rows_unchanged`). Une clé
   existante avec une empreinte différente est mise à jour (`rows_updated`) ;
   une clé absente est insérée (`rows_inserted`). `force_reprocess` recharge
   les lignes même quand l'empreinte est identique.
2. **Lots et transactions** : `charger_run` lit les lignes stagées valides du
   run par lots de 5 000 (`batch_size` paramétrable) et valide une transaction
   par lot. En cas d'erreur, le lot en cours est annulé (aucune ligne ni
   version SCD2 partielle), le run passe au statut `failed` avec le message
   d'erreur, et les lots déjà validés restent chargés.
3. **SCD2** (`app/loaders/scd2.py`) : `customers` et `products` reçoivent une
   colonne `version` (unique avec la clé métier) en plus de `is_current`,
   `valid_from` et `valid_to`. Un attribut modifié ferme la version courante
   (`is_current = false`, `valid_to` renseigné) puis crée une nouvelle version
   avec un numéro incrémenté. Revenir à une valeur antérieure crée une nouvelle
   version, sans réactiver l'ancienne. La contrainte partielle unique sur
   `(clé, is_current)` empêche deux lignes courantes pour la même clé. Une
   horloge UTC strictement croissante garantit `valid_to > valid_from`.
4. **Migration `0004`** réversible : ajoute `sales.row_checksum`,
   `customers.version`, `products.version` (avec renumérotation des lignes
   existantes et contraintes uniques `(clé, version)`) et
   `pipeline_runs.load_report` (`jsonb`).
5. **Traçabilité** : le rapport de chargement (`rows_loaded`, `rows_inserted`,
   `rows_updated`, `rows_unchanged`, `customer_versions_created`,
   `product_versions_created`, `scd2_versions_created`, `batches_processed`,
   `force_reprocess`, `errors`) est enregistré dans
   `pipeline_runs.load_report`. Aucun nouvel endpoint public n'est ajouté.

## Conséquences

- Rejouer un run ou enchaîner plusieurs runs ne crée aucun doublon de vente ni
  de version SCD2 inutile.
- Chaque changement de référentiel est historisé et daté ; une seule version
  courante existe par clé métier.
- Un lot en échec est isolé : les lots précédents restent chargés et le run
  porte l'erreur.
- Limite connue : la reprise ciblée d'un lot en échec et la consultation
  exposée des rapports arrivent en semaine 4.
