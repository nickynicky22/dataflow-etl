"""Gabarit HTML commun aux écrans de l'interface (rail, en-tête, pied)."""

from __future__ import annotations

from app import __version__
from app.ui.theme import echapper

# (chemin, libellé, icône)
ONGLETS: tuple[tuple[str, str, str], ...] = (
    ("/ui", "Vue d'ensemble", "grille"),
    ("/ui/sources", "Sources", "source"),
    ("/ui/pipeline", "Pipeline", "flux"),
    ("/ui/runs", "Historique des runs", "historique"),
    ("/ui/impact", "Impact", "cible"),
)

ICONES: dict[str, str] = {
    "grille": ('<path d="M3 3h6v6H3zM11 3h6v6h-6zM3 11h6v6H3zM11 11h6v6h-6z"/>'),
    "source": (
        '<ellipse cx="9" cy="4.5" rx="5.5" ry="2.2"/>'
        '<path d="M3.5 4.5v4.5c0 1.2 2.5 2.2 5.5 2.2s5.5-1 5.5-2.2V4.5"/>'
        '<path d="M3.5 9v4.5c0 1.2 2.5 2.2 5.5 2.2s5.5-1 5.5-2.2V9"/>'
    ),
    "flux": (
        '<circle cx="4" cy="4" r="1.6"/><circle cx="14" cy="9" r="1.6"/>'
        '<circle cx="4" cy="14" r="1.6"/><path d="M5.5 4.8 12.6 8.2M5.5 13.2l7.1-3.4"/>'
    ),
    "historique": ('<circle cx="9" cy="9" r="6"/><path d="M9 5.5V9l2.4 1.6"/>'),
    "cible": (
        '<circle cx="9" cy="9" r="6"/><circle cx="9" cy="9" r="2.4"/>'
        '<path d="M9 1.5v2M9 14.5v2M1.5 9h2M14.5 9h2"/>'
    ),
    "livre": (
        '<path d="M3 4.2c2.2-.9 4.2-.9 6 0 1.8-.9 3.8-.9 6 0v9.6c-2.2-.9-4.2-.9-6 0-1.8-.9-3.8-.9-6 0z"/>'
        '<path d="M9 4.2v9.6"/>'
    ),
    "fleche": '<path d="M4 14 14 4M6.5 4H14v7.5"/>',
    "alerte": ('<path d="M9 2.2 16 14.5H2z"/><path d="M9 7v3.6M9 12.8v.2"/>'),
    "info": '<circle cx="9" cy="9" r="6.5"/><path d="M9 8v4.5M9 5.6v.2"/>',
    "check": '<path d="M3.5 9.5 7.2 13l7.3-8"/>',
    "vide": ('<path d="M2.5 5.2h4l1.3 2h5.7v7.6h-11z"/><path d="M2.5 5.2V4h11v3.2"/>'),
}


def icone(nom: str, classe: str = "") -> str:
    """Retourne une icône SVG décorative (trait 1,5 px, currentColor)."""
    chemin = ICONES.get(nom, ICONES["info"])
    attr = f' class="{classe}"' if classe else ""
    return (
        f'<svg{attr} viewBox="0 0 18 18" width="18" height="18" fill="none" '
        'stroke="currentColor" stroke-width="1.5" stroke-linecap="round" '
        f'stroke-linejoin="round" aria-hidden="true" focusable="false">{chemin}</svg>'
    )


def page(
    titre: str,
    contenu: str,
    *,
    actif: str | None = None,
    sous_titre: str | None = None,
    surtitre: str | None = None,
    actions: str = "",
) -> str:
    """Assemble une page complète : rail de navigation, en-tête et pied."""
    liens = []
    for href, libelle, nom_icone in ONGLETS:
        courant = ' aria-current="page"' if href == actif else ""
        liens.append(
            f'<a class="nav__lien" href="{href}"{courant}>'
            f"{icone(nom_icone)}<span>{echapper(libelle)}</span></a>"
        )
    liens.append(
        f'<a class="nav__lien nav__lien--discret" href="/docs">'
        f"{icone('livre')}<span>API (docs)</span></a>"
    )
    bloc_sous_titre = f'<p class="sous-titre">{echapper(sous_titre)}</p>' if sous_titre else ""
    bloc_surtitre = (
        f'<p class="surtitre">DataFlow ETL <span aria-hidden="true">/</span> '
        f"<strong>{echapper(surtitre)}</strong></p>"
        if surtitre
        else '<p class="surtitre">DataFlow ETL</p>'
    )
    bloc_actions = f'<div class="titre-page__actions">{actions}</div>' if actions else ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta name="color-scheme" content="dark">\n'
        f"<title>{echapper(titre)} — DataFlow ETL</title>\n"
        '<link rel="stylesheet" href="/ui/static/tokens.css">\n'
        '<link rel="stylesheet" href="/ui/static/app.css">\n'
        '<script src="/ui/static/app.js"></script>\n'
        "</head>\n<body>\n"
        '<a class="lien-evitement" href="#contenu">Aller au contenu</a>\n'
        '<div class="coque">\n'
        '<aside class="rail" aria-label="Navigation DataFlow ETL">\n'
        '<a class="marque" href="/ui">'
        '<span class="marque__sigle" aria-hidden="true">DF</span>'
        "<span>DataFlow ETL<small>Suivi des pipelines</small></span></a>\n"
        f'<nav class="nav" aria-label="Navigation principale">{"".join(liens)}</nav>\n'
        '<div class="rail__pied">'
        '<p><span class="pastille" aria-hidden="true"></span>API /api/v1 en écoute</p>'
        f"<p>v{echapper(__version__)} · interface locale</p>"
        "</div>\n"
        "</aside>\n"
        '<div class="zone">\n'
        '<main id="contenu" class="contenu" tabindex="-1">\n'
        '<header class="titre-page"><div>'
        f"{bloc_surtitre}<h1>{echapper(titre)}</h1>{bloc_sous_titre}</div>"
        f"{bloc_actions}</header>\n"
        f"{contenu}\n"
        "</main>\n"
        '<footer class="pied">'
        f"<span>DataFlow ETL v{echapper(__version__)} — collecte, contrôle qualité, "
        "chargement traçable.</span>"
        "<span>API versionnée sous <code>/api/v1</code> · "
        '<a href="/ui/runs">Historique des runs</a></span>'
        "</footer>\n"
        "</div>\n"
        "</div>\n"
        "</body>\n</html>\n"
    )
