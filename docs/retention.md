# Rétention des données

La rétention supprime les données trop anciennes. Elle ne supprime jamais une
vente. Toute donnée dont dépend une vente conservée reste en place, pour que la
lignée (vente → ligne brute → fichier → run) reste lisible.

## Réglages

| Variable | Défaut | Ce qu'elle limite |
| --- | --- | --- |
| `DATAFLOW_RETENTION_ENABLED` | `true` | Active la tâche quotidienne de nettoyage |
| `DATAFLOW_RETENTION_HOUR` / `_MINUTE` | `03:00` | Heure de la tâche (fuseau du planificateur) |
| `DATAFLOW_RETENTION_IMPORT_FILES_DAYS` | `90` | Âge maximal des fichiers importés |
| `DATAFLOW_RETENTION_RAW_RECORDS_DAYS` | `30` | Âge maximal des lignes brutes isolées |
| `DATAFLOW_RETENTION_RUNS_DAYS` | `180` | Âge maximal des runs sans vente conservée |

Une durée de `0` rend la donnée immédiatement éligible. Les valeurs se changent
dans `.env`, sans redémarrage du code.

## Ce qui est supprimé

1. **Runs anciens** : un run plus vieux que `RUNS_DAYS` est supprimé s'il
   n'apparaît dans aucune vente (`sales.run_id`). Supprimer un run ne supprime
   pas ses fichiers : leur lien devient vide, et les fichiers suivent leur
   propre durée.
2. **Fichiers importés anciens** : un fichier plus vieux que `FILES_DAYS` est
   supprimé si aucune vente conservée ne dépend de lui, ni directement (ligne
   stagée → ligne brute → fichier), ni par son run (données chargées avant la
   lignée). La suppression du fichier supprime en cascade ses lignes brutes,
   ses lignes stagées et ses rejets.
3. **Lignes brutes isolées** : une ligne brute plus vieille que `RAW_DAYS` est
   supprimée si aucune vente conservée ne dépend d'elle (directement ou par son
   run). Un rejet reste enregistré : son lien vers la ligne brute devient vide,
   mais le motif et le payload sont gardés.

## Ce qui est gardé

- Toutes les ventes (`sales`), sans exception.
- Les runs, fichiers et lignes brutes dont dépend une vente conservée.
- Les sources, pipelines et comptes : ce sont des déclarations, pas des données
  de run.
- Les rejets, même quand la ligne brute disparaît : motif, champ, valeur brute
  et payload restent consultables.

## Utilisation

```bash
dataflow retention --dry-run --json   # audit : ce qui serait supprimé
dataflow retention                    # applique la purge
```

La même purge tourne chaque jour via APScheduler (tâche
`dataflow-retention-nettoyage`, identifiant stable). En cas d'erreur, la
transaction est annulée et l'erreur est journalisée en JSON.

## Compteurs du rapport

- `runs_supprimes`, `fichiers_supprimes`, `lignes_brutes_supprimees` : éléments
  réellement supprimés (ou qui le seraient en mode audit).
- `runs_gardes_pour_lignee`, `fichiers_gardes_pour_lignee` : éléments plus vieux
  que le seuil, mais conservés parce qu'une vente en dépend.
- `seuil_*` : date limite calculée pour chaque catégorie.
