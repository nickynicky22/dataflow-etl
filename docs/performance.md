# Benchmark — 100 000 lignes de ventes

## Résumé

| Indicateur | Valeur mesurée |
| --- | --- |
| Lignes traitées | **100 000** (fichier CSV de 11,9 Mo) |
| Durée totale du pipeline | **275,6 s** (4 min 36 s) |
| Débit global (import → chargement) | **362,9 lignes/s** |
| Lignes valides stagées | 91 700 (91,7 %) |
| Lignes rejetées | 8 300 (8,3 %) |
| Avertissements qualité | 11 000 |
| Ventes chargées | 91 700 en 19 lots de 5 000, **0 lot en échec**, 0 doublon |
| Pic mémoire Python (`tracemalloc`) | 850,7 Mo (pic processus 2 099,9 Mo, instrumentation incluse) |

## Machine et méthode

**Machine utilisée**

| Élément | Valeur |
| --- | --- |
| Système | Windows 11, AMD64 |
| Processeur | Intel64 Family 6 Model 140 Stepping 1, GenuineIntel — 8 cœurs logiques |
| Mémoire RAM | 15,8 Go |
| Python | 3.14.6 dans `.venv` |
| Base | PostgreSQL 18.4 local, port 5432, base `dataflow_etl`, connexion `psycopg` 3 |
| Date d'exécution | 2026-12-27 à 15:27 UTC |

**Jeu de données** : `data/demo/sales_dirty.csv` (1 000 lignes réelles avec défauts
volontaires) est répété jusqu'à 100 000 lignes par `scripts/benchmark_100k.py`.
Chaque ligne reçoit un `transaction_id` unique au format `TXN-<marque>-<numéro>`
pour isoler les performances des rejets massifs de doublons. Le fichier généré
contient donc le même mélange de lignes saines, dates invalides, quantités
négatives, devises inconnues et formats à normaliser que le jeu de démonstration
(91,7 % de lignes valides contre 89 % sur le jeu de 1 000 lignes, où 27 doublons
sont conservés).

**Protocole** :

1. génération du CSV dans le dossier temporaire système (0,49 s, non comptée
   dans le temps pipeline) ;
2. création d'une source, d'un pipeline et d'un run dédiés ;
3. chronométrage `time.perf_counter()` de chaque étape :
   `import_file` → `transformer_run` → `charger_run(batch_size=5000)` ;
4. mémoire mesurée par `tracemalloc` (pic Python réinitialisé à chaque étape)
   et par `GetProcessMemoryInfo` (pic de working set du processus) ;
5. contrôle des compteurs en base (`raw_records`, `staged_records`,
   `rejected_records`, `sales`) ;
6. suppression complète des données du benchmark en fin d'exécution (option
   `--garder` pour les conserver).

**Reproduire** :

```bash
.venv/Scripts/python.exe scripts/benchmark_100k.py --lignes 100000 --batch-size 5000
```

## Résultats par étape

| Étape | Lignes traitées | Durée | Débit | Pic mémoire Python |
| --- | ---: | ---: | ---: | ---: |
| **Import** CSV → `raw_records` | 100 000 lues, 100 000 insérées | 48,23 s | **2 073 lignes/s** | 422,2 Mo |
| **Transformation + qualité Q1–Q10** | 100 000 lues, 91 700 valides, 8 300 rejetées | 123,32 s | **811 lignes/s** | 850,7 Mo |
| **Chargement idempotent + SCD2** | 91 700 chargées (19 lots de 5 000) | 104,04 s | **881 lignes/s** | 82,5 Mo |
| **Total pipeline** | 100 000 lignes | **275,59 s** | **362,9 lignes/s** | 850,7 Mo |

Détail du chargement : 91 700 ventes insérées, 0 mise à jour, 0 inchangée,
11 versions SCD2 créées (clients/produits dont les attributs différaient du
référentiel déjà chargé), 19 lots traités, 0 lot en échec.

Mémoire du processus : 96,3 Mo avant le démarrage du pipeline, pic à 2 099,9 Mo
pendant l'exécution. Le pic inclut l'instrumentation `tracemalloc` (suivi de
chaque allocation Python), qui gonfle nettement la consommation réelle ; le pic
Python seul est de 850,7 Mo, atteint pendant la transformation (objets Pydantic
et lignes ORM chargées en mémoire). Le chargement par lots redescend à 82,5 Mo
de mémoire Python suivie.

## Points d'attention et actions de durcissement

- **Limite PostgreSQL de paramètres** : la transformation interrogeait les
  lignes déjà traitées avec un seul `IN (...)` de 100 000 identifiants, refusé
  par PostgreSQL au-delà de 65 535 paramètres. La requête est désormais découpée
  par lots de 5 000 (`TAILLE_LOT_REQUETE` dans `app/transform/pipeline.py`).
- **Préchargement des ventes** : le chargement faisait une requête `SELECT` par
  ligne pour vérifier l'existence de la clé métier. Il précharge maintenant
  les ventes existantes en une requête par lot de 5 000
  (`_precharger_ventes` dans `app/loaders/chargement.py`), sans changer la
  sémantique (même clé + même empreinte = inchangée).
- **Goulots restants** : la transformation (validation Pydantic ligne à ligne,
  ~811 lignes/s) et l'insertion ORM par lots sont les étapes les plus longues.
  Pour des volumes supérieurs à 1 million de lignes, les pistes seraient
  `execute_values`/`COPY` pour l'import, des modèles Pydantic compilés ou un
  traitement vectorisé, et un découpage du run en sous-lots.
- **Ordre de grandeur** : sur ce PC, 100 000 lignes se traitent en moins de
  5 minutes, très en dessous de l'objectif RTO de 2 h pour une restauration.
  Un chargement quotidien de 100 000 lignes reste largement dans une fenêtre
  nocturne.
