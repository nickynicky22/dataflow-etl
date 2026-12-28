# ADR 0013 — Refonte visuelle de l'interface

## Statut

Accepté — V2, fin 2026.

## Contexte

Les cinq écrans `/ui` du MVP partageaient un CSS unique embarqué dans
`app/ui/theme.py` (`CSS_BASE`). Le rendu fonctionnait mais restait sobre et
générique : hiérarchie visuelle faible, statuts peu lisibles, aucun mouvement,
pas de vraie grille de bureau. Il fallait une interface sombre et technique,
cohérente avec un outil de données, sans casser les routes, l'API, la CLI, les
migrations ni le rapport HTML autonome.

## Décision

1. **Design system séparé** : `app/ui/static/tokens.css` (couleurs, typographie,
   espacements, rayons, durées, courbes, largeurs), `app/ui/static/app.css`
   (composants et écrans) et `app/ui/static/app.js` (motion, JS natif, chargé
   dans `<head>` pour ajouter `html.js` avant le rendu). Servis par `StaticFiles`
   sur `/ui/static`, sans CDN ni dépendance Python nouvelle, polices système.
2. **Direction** : fonds `#07090c` / `#0b0e13`, surfaces `#0f131a`, un seul
   accent orange signal `#ff7a2f`. Les statuts gardent un code couleur propre
   (succès vert `#42d392`, échec rouge `#ff5d6c`, avertissement jaune `#ffd166`,
   info bleu `#6cb6ff`) et sont toujours accompagnés d'un libellé français
   (pastille + texte, jamais la couleur seule). Titres serrés, petites
   capitales, chiffres en `tabular-nums`, beaucoup d'air.
3. **Pages découpées** : `app/ui/layout.py` (rail, en-tête, pied, icônes SVG),
   `app/ui/composants.py` (KPI, jauges, tableaux, onglets, alertes, états vides,
   squelettes, graphique de débit), `app/ui/pages.py`, `app/ui/pages_detail.py`,
   `app/ui/pages_impact.py`. `pages.py` réexporte les rendus historiques pour
   que les imports existants restent valides.
4. **Motion utile et parcimonieuse** : compteurs, jauges, tracé du graphique à
   la révélation (`IntersectionObserver`, `pathLength="1"`), transitions
   d'onglets, frise à cinq étapes sur le détail d'un run dont la progression
   suit le défilement. Les valeurs finales sont rendues par le serveur ; sans
   JavaScript, un graphique reste visible et `prefers-reduced-motion` neutralise
   toute animation.
5. **Accessibilité** : contraste AA, focus visible (contour orange), lien
   d'évitement, onglets ARIA au clavier (flèches, `Home`, `Fin`), tableaux avec
   en-têtes, responsive jusqu'à 390 px (rail défilant horizontalement), styles
   d'impression.
6. **Compatibilité** : `CSS_BASE` et `badge_statut` de `app/ui/theme.py` ne
   changent pas, car le rapport HTML autonome (`app/runs/rapport.py`) les
   utilise. `badge()` dans `composants.py` enveloppe `badge_statut` et traduit
   le libellé. Les routes `/ui*`, les textes et les liens attendus par les tests
   sont conservés ; aucun changement de schéma, aucune migration.

## Conséquences

- Le rendu est plus lisible et plus dense sans dépendance externe ni build.
- Les maquettes et références sont dans `docs/design/`, les captures réelles
  bureau mobile dans `docs/screenshots/ui/`.
- Limite : deux maquettes mobiles (vue d'ensemble et détail de run) ont été
  laissées de côté, le générateur d'images étant saturé ; les captures réelles
  mobiles les remplacent dans le README.
- Le CSS du rapport HTML autonome reste distinct et plus ancien : une
  harmonisation pourra suivre si le besoin se confirme.
