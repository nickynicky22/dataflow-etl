# ADR 0011 — Lignée visuelle et vue d'impact

## Statut

Accepté — V2, semaine 3.

## Contexte

La lignée existait en JSON dans l'API (`GET /api/v1/sales/{key}/lineage`) et en
tableau dans le rapport PDF. Un utilisateur devait lire des identifiants pour
comprendre le parcours. Il manquait aussi une réponse simple à « si je rejoue ce
fichier, si je corrige cette règle ou si je change ce contrat, qu'est-ce qui est
concerné ? ».

## Décision

1. **Parcours visuel** (`app/runs/parcours.py`, `/ui/sales/{key}/lineage`) :
   réutilise `lignee_vente` pour trouver la chaîne, puis charge les objets
   (fichier, brut, staging, rejets, run, versions SCD2). Affichage en cartes
   numérotées avec flèches et libellés de flux (import, contrôle qualité,
   chargement, référentiels), en HTML/CSS simple, sans JavaScript. Une seconde
   entrée `/ui/raw/{id}/lineage` montre le cas d'une ligne rejetée.
2. **Vue d'impact** (`app/runs/impact.py`, `/ui/impact`) :
   - par fichier (`?file_id=`) : runs, rejets par règle, ventes liées, volumes ;
   - par règle (`?rule=`) : rejets, fichiers touchés, runs et ventes des runs ;
   - par contrat (`?contract=`) : réutilise `detecter_derive` sur les colonnes
     mémorisées et, pour le contrat des ventes, sur un échantillon des lignes
     brutes stockées ; agrège les écarts et liste les règles qualité liées.
   La page d'accueil liste les fichiers récents, les règles Q1 à Q10 et les
   contrats disponibles.
3. **Accès et protection** : les pages sont servies par `/ui`, donc protégées par
   le rôle lecture déjà en place (`reader`, `operator` ou `admin`). Un lien part
   du détail d'un run (ventes listées, bouton « Vue d'impact du fichier ») et un
   onglet « Impact » est ajouté à la navigation.
4. **Cas vides** : vente, ligne brute, fichier, règle ou contrat introuvable
   renvoie une page 404 lisible (« n'existe pas », « aucune donnée ») ; une
   donnée sans vente, sans rejet ou sans écart affiche un message explicite.
5. **Aucun changement de schéma** : pas de migration cette semaine. Les services
   existants sont réutilisés, les nouvelles fonctions ne font que lire.

## Conséquences

- Un utilisateur non technique suit le chemin d'une donnée sans lire d'API.
- Avant de rejouer un fichier ou de changer un contrat, il voit les runs, ventes
  et rejets concernés.
- Les pages restent légères (HTML rendu côté serveur) et lisibles sur mobile.
- Limite : l'impact d'un contrat sur les valeurs repose sur les lignes brutes
  conservées ; après rétention, seuls la structure et les rejets restent
  observables.
