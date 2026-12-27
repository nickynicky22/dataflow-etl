# ADR 0010 — Rapport PDF, rôles fins et rétention automatisée

## Statut

Accepté — V2, semaine 2.

## Contexte

Le rapport qualité existait en HTML, lisible par un développeur mais peu adapté à
une personne non technique ou à une impression. Les rôles se limitaient à
`reader` et `admin`, sans rôle d'exploitation. La base accumulait fichiers,
lignes brutes et runs sans politique de conservation. Il fallait aussi produire
une preuve réelle, un PDF sur le run de démonstration.

## Décision

1. **Rapport PDF avec ReportLab** (`app/runs/rapport_pdf.py`) : bibliothèque
   Python installée par `pip`, aucun service externe. Le document A4 contient un
   résumé en langage simple, les chiffres clés expliqués en une phrase, un
   glossaire concret, deux graphiques (volumes et rejets par règle), les rejets
   par règle et par champ avec un exemple de ligne fautive, la lignée simple des
   ventes, et une conclusion avec des actions. En-tête, pied de page, date et
   numérotation `Page X / Y`.
2. **Deux canaux d'export** : `GET /api/v1/runs/{id}/report.pdf` (authentifié,
   rôle lecture suffisant) et `dataflow report <run_id> --output <fichier>`. Un
   bouton PDF est ajouté au détail d'un run dans `/ui`.
3. **Trois rôles** : `reader` (lecture), `operator` (lecture, lancement
   `POST /api/v1/runs`, reprise de lot `POST /api/v1/runs/{id}/resume`) et
   `admin` (tout, plus gestion des comptes). Migration `0008` réversible ; le
   downgrade repasse les comptes `operator` en `reader` avant de restaurer
   l'ancienne contrainte. Un refus de droit renvoie `403` avec un message qui
   nomme le rôle requis.
4. **Rétention** (`app/retention.py`, tâche APScheduler
   `dataflow-retention-nettoyage`, commande `dataflow retention`) : durées
   séparées pour fichiers, lignes brutes et runs. La purge ne supprime que les
   données plus anciennes que le seuil, et seulement si aucune vente conservée
   n'en dépend, directement ou par le run. Les ventes ne sont jamais supprimées.
   Détail dans `docs/retention.md`.
5. **Preuve** : un PDF réel est généré sur le run de démonstration 126
   (`docs/rapports/rapport_qualite_run_126.pdf`), et un test lit le PDF produit
   par l'API avec pypdf pour vérifier les sections attendues.

## Conséquences

- Une personne non technique peut lire, imprimer et juger un run sans aide.
- Un compte d'exploitation peut lancer et reprendre un run sans pouvoir gérer
  les comptes.
- La base ne grossit plus indéfiniment, et la lignée des ventes reste
  consultable : la purge est conservatrice, elle préfère garder en cas de doute.
- Limites : le PDF reflète les données au moment de l'export ; la rétention
  s'applique aux données de run, pas aux ventes ni aux déclarations.
