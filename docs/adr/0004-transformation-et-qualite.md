# ADR 0004 — Transformation typée, règles qualité et rejets motivés

## Statut

Accepté — semaine 2.

## Contexte

Les lignes brutes de `raw_records` sont hétérogènes : espaces parasites, dates
françaises ou ISO, séparateurs de milliers, devises en casse variable, doublons
et valeurs hors référentiel. Il faut produire des lignes typées dans
`staged_records`, rejeter les lignes non conformes avec un motif exploitable, et
fournir des indicateurs qualité par run sans rendre la transformation non
rejouable.

## Décision

1. **Modèles Pydantic stricts** dans `app/transform/models.py`
   (`ClientNormalise`, `ProduitNormalise`, `SaleNormalise`) : `extra="forbid"`,
   mode strict, longueurs, motifs, énumérations (`Literal`), `Decimal` pour les
   montants et `amount = quantity × unit_price` calculé. La normalisation
   s'exécute dans des validateurs `mode="before"` (`app/transform/normalisation.py`).
2. **Règles qualité Q1 à Q10** dans `app/quality/rules/`, un module par règle
   (`q01_transaction_id.py` … `q10_currency_format.py`). Chaque règle expose un
   `Regle` immuable : code stable, libellé court, sévérité (`bloquante` ou
   `avertissement`), champ et fonction de vérification renvoyant un motif lisible.
   Q1 à Q8 sont bloquantes ; Q9 et Q10 sont des avertissements conservés dans
   `staged_records.quality_warnings`. Une règle bloquante crée un
   `rejected_records` par violation (code, champ, valeur brute, message,
   `run_id`, `raw_record_id`, payload brut).
3. **Migration `0003`** réversible : ajoute à `rejected_records` `field_name`,
   `raw_value`, `run_id`, `raw_record_id` et l'unicité `(raw_record_id,
   rule_code)` ; à `staged_records` `run_id`, `entity_type`, `quality_warnings` ;
   à `pipeline_runs` `quality_report` (`jsonb`).
4. **Indicateurs** dans `app/quality/indicateurs.py` : `calculer_indicateurs`
   calcule lignes lues, valides, rejetées, taux global, taux par règle et par
   champ, avertissements par règle. `transformer_run` les enregistre dans
   `pipeline_runs.quality_report` et met à jour les volumes du run. Aucun
   endpoint public n'est ajouté tant qu'un besoin d'accès externe n'existe pas.
5. **Rejouabilité** : `transformer_run` ignore toute ligne brute déjà présente
   dans `staged_records` ou `rejected_records` (`rows_skipped`) et réinitialise
   le contexte d'unicité Q1 avec les clés déjà stagées du run.

## Conséquences

- Chaque rejet est traçable jusqu'à la ligne brute et au run, et chaque
  indicateur est recalculable depuis la base.
- La transformation est déterministe et idempotente : une relance ne crée pas
  de doublons.
- Les règles sont testables isolément ; la couverture mesurée sur
  `app.transform` et `app.quality` est de 90 %.
- Les limites connues : pas encore de chargement vers `sales`/`customers`/
  `products` (semaine 3), pas d'endpoint de consultation du rapport qualité
  (semaine 4).
