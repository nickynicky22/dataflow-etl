# Références de design — refonte de l'interface DataFlow ETL

Veille courte réalisée avant la refonte (décembre 2026). Chaque référence a été
consultée pour retenir des principes concrets, pas pour copier un écran.

| Interface | Ce qui est repris |
| --- | --- |
| **Linear** ([redesign](https://linear.app/now/how-we-redesigned-the-linear-ui), [refresh](https://linear.app/now/behind-the-latest-design-refresh)) | Mode sombre par défaut, interface quasi monochrome, un seul accent réservé aux actions et à l'état courant. Listes denses sans bruit visuel, statuts par petites formes colorées. Titres serrés (Inter Display), beaucoup de noir autour des données. |
| **Vercel / Geist** ([Geist](https://vercel.com/geist/introduction)) | Surfaces presque noires, bordures 1 px, couleur réservée au sens (succès, échec). Typographie nette, très haut contraste, primaire blanc ou accent unique. Les métriques passent après l'état de la chose. |
| **Dagster** ([UI](https://dagster.io/docs/guides/operate/webserver)) | Vue d'ensemble en « usine » : onglets par objet (runs, jobs, schedules), page détail avec onglets, graphe de dépendances et journal lisible. Le run est l'unité de lecture. |
| **Apache Airflow 3** ([UI](https://airflow.apache.org/docs/apache-airflow/stable/ui.html)) | Barre de statuts récents par pipeline, matrice de runs, onglets Grid / Graph / Runs / Logs. Le détail d'un run montre l'état des étapes et le journal côte à côte. |
| **Prefect** ([refonte Runs](https://www.danielsauble.com/prefect)) | Historique de runs comme une chronologie : un point par run, couleur = statut, axe = temps. Filtres de statut en haut de liste. |
| **Fivetran** ([dashboard](https://fivetran.com/docs/getting-started/fivetran-dashboard), [statuts](https://fivetran.com/docs/getting-started/fivetran-dashboard/connectors/status)) | Statuts normalisés (succeeded, failed, running, pending, paused), graphique « Sync History » découpé en segments (extract, process, load). L'historique devient une frise d'exécution. |
| **Grafana** ([refresh](https://grafana.com/whats-new/2026-10-26-grafana-visual-ui-refresh)) | Panneaux à bords discrets, thème sombre profond, grands nombres avec seuils colorés, moins de chrome et des bordures qui séparent navigation et contenu. |
| **Supabase** ([exemples](https://www.925studios.co/blog/saas-dashboard-design-examples-2026)) | Tableau de bord sombre dense mais lisible : contraste maîtrisé et un seul accent pour les actions utiles. |
| **n8n** ([exécutions](https://codingkit.com/n8n/interface/)) | Onglet « Executions » : liste des runs à gauche, état de chaque nœud à droite, nœud en échec entouré de rouge. |
| **Metabase** ([ETL dashboard](https://www.metabase.com/dashboards/etl-dashboard?use_case=ea)) | Hiérarchie d'un tableau de bord ETL : santé et volumétrie en haut, tendance de débit ensuite, table de fraîcheur et détail en bas. |
| **Observable** ([canvases](https://observablehq.com/blog/clarifying-data-flow-in-observable-canvases)) | Graphe de flux comme un DAG lisible : nœuds, arêtes, sens du flux mis en avant sans décoration superflue. |

## Décisions retenues pour DataFlow ETL

- **Sombre, un accent orange signal** (`#ff7a2f`) : les statuts gardent leur code
  couleur (vert, rouge, jaune, bleu), le reste est neutre. Aucun dégradé violet,
  aucune ombre portée sur toutes les cartes.
- **Rail latéral fixe** sur bureau, barre compacte défilante sur mobile (390 px).
- **Chiffres en premier** : les KPI sont de très grands nombres en `tabular-nums`,
  avec libellés en petites capitales et un seul chiffre vedette par écran.
- **Statuts par pastille + libellé** (point coloré, bordure teintée, monospace),
  jamais la couleur seule.
- **Frise d'exécution** sur le détail d'un run : Extraction → Staging →
  Validation → Chargement → Export, avec progression liée au défilement.
- **Historique = tableau dense** avec filtres par statut et compteurs, liens
  directs vers le détail ; les volumes sont alignés à droite.
- **Graphe de débit en SVG** dessiné par les styles à l'apparition (tracé animé),
  sans bibliothèque externe.
- **Onglets accessibles** (rôles ARIA, flèches clavier, transition courte) pour
  le pipeline et la vue d'impact.
- **Mouvement utile seulement** : compteurs, jauges, tracé du graphique, frise.
  `prefers-reduced-motion` neutralise tout.
