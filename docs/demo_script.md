# Script de démo vidéo — DataFlow ETL (2 min 45)

> **Note sur l'enregistrement** : aucune démo vidéo narrée n'a pu être produite
> sur ce PC (pas de microphone ni de voix de synthèse validée). Ce document
> fournit le scénario minuté, les écrans et le texte à dire pour enregistrer la
> vidéo avec OBS ou l'outil de capture d'écran de Windows.

## Préparation (avant d'appuyer sur Enregistrer)

```bash
source .venv/Scripts/activate
python -m alembic upgrade head
dataflow --log-level ERROR user create admin --role admin          # saisie masquée
dataflow --log-level ERROR user create lecteur --role reader
dataflow --log-level ERROR run data/demo/sales_dirty.csv --pipeline demo --source demo-source --correlation-id demo-video
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Fermer les onglets inutiles, zoom navigateur à 100 %, fenêtre 1366×900.
- Se connecter une fois avec `lecteur` sur `http://127.0.0.1:8000/ui` pour
  montrer le contrôle d'accès, puis utiliser `admin` pour la suite.
- Durée totale visée : **2 min 45** (minimum 2 min, maximum 3 min).

---

## 0:00 – 0:20 · Accroche (terminal + schéma mental)

**Écran** : terminal à la racine du projet, puis README (section « Ce que le
projet démontre »).

**Texte à dire** :
> « DataFlow ETL consolide des ventes venues de fichiers CSV et d'API
> hétérogènes vers PostgreSQL. Chaque ligne est contrôlée, rejetée avec un
> motif lisible si elle est invalide, puis chargée de façon idempotente et
> traçable. Voici le parcours complet, de l'import au rapport qualité. »

**Action** : lancer `dataflow validate data/demo/sales_dirty.csv` et montrer le
JSON : 1 000 lignes lues, 890 valides, 110 rejetées, règles Q1 à Q10.

---

## 0:20 – 0:45 · CLI : exécution complète

**Écran** : terminal.

**Commande** :
```bash
dataflow run data/demo/sales_dirty.csv --pipeline demo-video --source demo-source --correlation-id demo-video-1
```

**Texte à dire** :
> « La CLI exécute les trois étapes : import dans la zone brute avec empreinte
> SHA-256, transformation typée et règles qualité Q1 à Q10, puis chargement par
> lots avec upsert par clé métier et historisation SCD2 des clients et
> produits. Le même fichier rejoué n'est pas rechargé : l'empreinte SHA-256
> bloque le doublon. »

**Action** : montrer `status: success`, `rows_read: 1000`, `rows_valid: 890`,
`rows_inserted: 890`, `correlation_id`.

---

## 0:45 – 1:05 · Écran 1 : vue d'ensemble

**Écran** : `http://127.0.0.1:8000/ui` (authentification Basic demandée).

**Texte à dire** :
> « L'interface est servie par la même application. Sans identifiants, tout
> est fermé ; avec un compte lecteur, je vois les compteurs, la répartition
> des statuts et les derniers runs. Les en-têtes de sécurité et la limitation
> de débit sont actifs sur chaque réponse. »

**Action** : passer le curseur sur les cartes Sources, Pipelines, Runs,
Fichiers importés, Ventes chargées.

---

## 1:05 – 1:20 · Écran 2 : sources

**Écran** : `http://127.0.0.1:8000/ui/sources`.

**Texte à dire** :
> « Chaque source déclarée est reliée à ses pipelines, au nombre de runs, aux
> fichiers importés et à son dernier run. On voit d'où viennent les données et
> quel volume a été traité. »

---

## 1:20 – 1:35 · Écran 3 : pipeline

**Écran** : `http://127.0.0.1:8000/ui/pipeline`.

**Texte à dire** :
> « Le pipeline enchaîne import, transformation, chargement et suivi. Les dix
> règles qualité sont documentées avec leur sévérité : bloquante pour Q1 à Q8,
> avertissement pour Q9 et Q10, qui normalisent sans rejeter. »

**Action** : défiler jusqu'au tableau des règles Q1 à Q10.

---

## 1:35 – 1:50 · Écran 4 : historique des runs

**Écran** : `http://127.0.0.1:8000/ui/runs`.

**Texte à dire** :
> « L'historique liste les cent derniers runs avec leurs volumes par étape et
> un filtre par statut. Chaque exécution porte un identifiant de corrélation
> retrouvé dans les logs JSON. »

**Action** : cliquer sur le dernier run réussi (lien `#…`).

---

## 1:50 – 2:15 · Écran 5 : détail du run et rapport qualité

**Écran** : `http://127.0.0.1:8000/ui/runs/{id}`.

**Texte à dire** :
> « Le détail d'un run montre les volumes, le taux de rejet global à 11 %,
> les rejets par règle et par champ, le rapport de chargement avec les
> versions SCD2 créées, et les logs horodatés. Le bouton Rapport qualité
> exporte un HTML autonome avec les indicateurs et la lignée simple : de la
> vente chargée jusqu'au fichier source. »

**Action** : cliquer sur **Rapport qualité (HTML)**, puis revenir et cliquer
sur **Erreurs (CSV)** pour montrer le CSV des lignes rejetées (règle, champ,
valeur brute, motif).

---

## 2:15 – 2:35 · Rôles, tests et performance

**Écran** : terminal, puis `docs/performance.md` et `README.md`.

**Commandes** :
```bash
curl -i http://127.0.0.1:8000/api/v1/runs          # 401 sans identifiants
curl -i -u lecteur:motdepasse -X POST http://127.0.0.1:8000/api/v1/runs/1/resume   # 403
.venv/Scripts/python.exe scripts/benchmark_100k.py # déjà exécuté : voir docs/performance.md
```

**Texte à dire** :
> « Le rôle lecteur consulte mais ne peut pas reprendre un lot : la reprise
> est réservée au rôle administration. Le benchmark sur 100 000 lignes, la
> sauvegarde et la restauration testées par pg_dump et pg_restore, et les
> tests d'authentification, de rôles et de limitation de débit sont dans la
> suite pytest. Tout est vert, lint et typage compris. »

---

## 2:35 – 2:45 · Conclusion

**Écran** : README (architecture + captures).

**Texte à dire** :
> « Le MVP est livré en version 1.0 : un pipeline traçable, rejouable et
> mesuré, une interface protégée, une procédure de sauvegarde documentée et
> tagged v1.0. Merci de votre attention. »

---

## Checklist de tournage

- [ ] Base migrée `0006 (head)` et run de démonstration présent.
- [ ] Comptes `admin` et `lecteur` créés avant l'enregistrement.
- [ ] Aucun secret visible à l'écran (mot de passe masqué, pas de `.env`).
- [ ] Résolution 1280×720 minimum, texte lisible, curseur visible.
- [ ] Durée finale entre 2 min et 3 min.
- [ ] Relire et vérifier que chaque chiffre annoncé correspond à
      `docs/performance.md` et à la sortie de la CLI.
