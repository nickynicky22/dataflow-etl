"""Gabarit HTML commun aux écrans de l'interface."""

from __future__ import annotations

from app import __version__
from app.ui.theme import CSS_BASE, echapper

ONGLETS: tuple[tuple[str, str], ...] = (
    ("/ui", "Vue d'ensemble"),
    ("/ui/sources", "Sources"),
    ("/ui/pipeline", "Pipeline"),
    ("/ui/runs", "Historique des runs"),
    ("/ui/impact", "Impact"),
)


def page(
    titre: str,
    contenu: str,
    *,
    actif: str | None = None,
    sous_titre: str | None = None,
) -> str:
    """Assemble une page complète avec navigation et thème."""
    liens = []
    for href, libelle in ONGLETS:
        classe = ' class="actif"' if href == actif else ""
        liens.append(f'<a href="{href}"{classe}>{echapper(libelle)}</a>')
    liens.append('<a href="/docs">API (docs)</a>')
    bloc_sous_titre = f'<p class="sous-titre">{echapper(sous_titre)}</p>' if sous_titre else ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{echapper(titre)} — DataFlow ETL</title>\n"
        f"<style>{CSS_BASE}</style>\n"
        "</head>\n<body>\n"
        '<header class="barre"><div class="contenu">'
        '<span class="marque">DataFlow ETL <small>suivi des pipelines</small></span>'
        f'<nav class="principale">{"".join(liens)}</nav>'
        "</div></header>\n"
        f"<main><h1>{echapper(titre)}</h1>{bloc_sous_titre}{contenu}</main>\n"
        f'<footer class="pied">DataFlow ETL v{echapper(__version__)} — '
        "interface de démonstration, API sous /api/v1.</footer>\n"
        "</body>\n</html>\n"
    )
