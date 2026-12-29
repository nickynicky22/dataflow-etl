# Maquettes mobiles DataFlow ETL

Maquettes en HTML/CSS réel, ouvertes dans un navigateur. Elles servent de référence
pour les écrans mobiles de l'interface `/ui` (écran de 393 × 852, cadre iPhone récent).

## Fichiers

| Fichier | Écran représenté |
| --- | --- |
| `mobile-overview.html` | Vue d'ensemble : état du pipeline, chiffres clés, derniers runs |
| `mobile-run-detail.html` | Détail d'un run : étapes, qualité, rejets |
| `iphone-vue-ensemble.html` | La vue d'ensemble dans un cadre d'iPhone |
| `iphone-detail-run.html` | Le détail d'un run dans un cadre d'iPhone |
| `mobile-framed.html` | Les deux écrans côte à côte, avec cadre et légendes |

Les fichiers `iphone-*.html` et `mobile-framed.html` affichent `mobile-overview.html`
et `mobile-run-detail.html` dans une iframe : garde les cinq fichiers dans le même
dossier pour que les aperçus s'affichent.

## Rendus PNG

Les captures de ces maquettes sont dans `docs/design/maquettes/` :

- `01-mobile-vue-ensemble.png`, `02-mobile-detail-run.png` : sans cadre ;
- `01-iphone-vue-ensemble.png`, `02-iphone-detail-run.png` : dans le cadre iPhone.

## Palette

Fond `#0B1220`, panneaux `#111A2C`, lignes `#1E2A41`, accent orange `#F97316`,
texte `#F3F6FC`, texte atténué `#8A97B0`, succès `#34D399`, échec `#F87171`.
