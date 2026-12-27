# ADR 0007 — Interface web, contrats de données et rapport qualité

## Statut

Accepté — semaine 5.

## Contexte

Les fonctions de collecte, transformation, qualité, chargement et suivi existent
et sont exposées par l'API. Il manque une lecture simple pour un utilisateur non
technique, un cadre versionné pour comparer les données reçues aux attentes
(F14) et un rapport qualité exportable qui relie les indicateurs du run à la
lignée simple des ventes.

## Décision

1. **Écrans HTML rendus côté serveur** (`app/ui/`, routeur `app/api/routes/ui.py`) :
   cinq écrans sobres et lisibles sur mobile — vue d'ensemble (`/ui`), sources
   (`/ui/sources`), pipeline (`/ui/pipeline`), historique des runs (`/ui/runs`,
   filtre `?status=`) et détail d'un run (`/ui/runs/{id}`). Le HTML est assemblé
   en Python avec échappement systématique (`app/ui/theme.py`) et un CSS unique
   embarqué, sans moteur de template ni dépendance nouvelle. Les écrans
   réutilisent les fonctions et modèles de l'API existante
   (`lister_runs`, `detail_run`) et les services de suivi : aucune logique n'est
   dupliquée.
2. **Contrats de données versionnés** (`contracts/{clients,produits,ventes}.v1.json`) :
   un fichier JSON par entité avec type, caractère obligatoire, motif, domaine,
   bornes, longueur, formats de date et règles métier associées. Le chargeur
   `app/contracts/contrat.py` valide les contrats avec Pydantic et résout la
   dernière version disponible par entité.
3. **Détection de dérive** (`app/contracts/derive.py`) : compare la structure
   (champs manquants ou inattendus) puis les valeurs (obligatoires vides, types,
   formats, domaines, longueurs, bornes) et produit un `RapportDerive` lisible en
   JSON ou en texte, avec catégorie, champ, gravité, nombre d'occurrences et
   exemples. La CLI l'expose via `dataflow contract <contrat> <fichier> [--json]`
   (code de sortie `1` en cas de dérive).
4. **Rapport qualité exportable** (`app/runs/rapport.py`,
   `GET /api/v1/runs/{id}/report.html`) : document HTML autonome et
   imprimable contenant les volumes, le taux de rejet, les rejets par règle et
   par champ, les avertissements, le rapport de chargement, les logs et la
   lignée simple (vente → ligne stagée → brut → fichier source) des ventes du
   run, limitée aux 25 premières.
5. **Aucun changement de schéma** : les contrats et le rapport sont des fichiers
   et des vues, le schéma PostgreSQL reste en migration `0005 (head)`. Aucune
   migration `0006` n'est donc nécessaire ; la réversibilité `0005` reste
   couverte par `tests/test_migration_db.py`.

## Conséquences

- Le MVP est consultable dans un navigateur sans build front ni dépendance
  lourde, et reste testable avec le client de test FastAPI.
- Une dérive de contrat est signalée avant le traitement, avec un rapport
  exploitable en CI (`dataflow contract ...`).
- Chaque run peut être exporté en un rapport HTML partageable qui prouve les
  chiffres et la traçabilité jusqu'au fichier source.
