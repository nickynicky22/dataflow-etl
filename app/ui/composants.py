"""Composants HTML réutilisables : KPI, tableau, onglets, alertes, graphique."""

from __future__ import annotations

from app.api.routes.runs import RunSummary
from app.ui.layout import icone
from app.ui.theme import badge_statut, echapper


def nombre(valeur: int | float | None) -> str:
    """Formate un entier avec séparateur de milliers lisible."""
    if valeur is None:
        return "0"
    return f"{int(valeur):,}".replace(",", "\u202f")


LIBELLES_STATUT: dict[str, str] = {
    "success": "Réussi",
    "failed": "Échec",
    "partial": "Partiel",
    "running": "En cours",
    "pending": "En attente",
    "imported": "Importé",
    "processed": "Traité",
    "rejected": "Rejeté",
    "error": "Erreur",
}


def statut_libelle(statut: str) -> str:
    """Libellé français d'un statut technique, ou le statut brut s'il est inconnu."""
    return LIBELLES_STATUT.get(statut, statut)


def badge(statut: str) -> str:
    """Badge de statut standard (point coloré + libellé français)."""
    brut = badge_statut(statut)
    return brut.replace(f">{echapper(statut)}<", f">{echapper(statut_libelle(statut))}<")


def jauge(pourcentage: float, *, variante: str = "", libelle: str = "") -> str:
    """Barre de progression accessible, animée par data-jauge."""
    pct = max(0.0, min(100.0, pourcentage))
    classes = f"jauge jauge--{variante}" if variante else "jauge"
    aria = f' role="img" aria-label="{echapper(libelle or f"{pct:.0f} %")}"'
    return (
        f'<div class="{classes}"{aria}>'
        f'<span class="jauge__remplissage" data-jauge="{pct:.1f}" '
        f'style="--valeur:{pct:.1f}%"></span></div>'
    )


def kpi(
    libelle: str,
    valeur: str,
    *,
    note: str = "",
    variante: str = "",
    compteur: float | None = None,
    decimales: int = 0,
    unite: str = "",
    jauge_pct: float | None = None,
    jauge_variante: str = "",
    jauge_libelle: str = "",
) -> str:
    """Carte KPI : grand chiffre tabulaire, libellé en petites capitales."""
    classes = "kpi" + (f" {variante}" if variante else "")
    if compteur is not None:
        attrs = f' data-compteur="{compteur}"'
        if decimales:
            attrs += f' data-decimales="{decimales}"'
        valeur_html = f"<span{attrs}>{echapper(valeur)}</span>"
    else:
        valeur_html = echapper(valeur)
    bloc_unite = f"<small>{echapper(unite)}</small>" if unite else ""
    bloc_note = f'<p class="kpi__note">{note}</p>' if note else ""
    bloc_jauge = (
        '<div class="kpi__jauge">'
        + jauge(jauge_pct or 0, variante=jauge_variante, libelle=jauge_libelle)
        + "</div>"
        if jauge_pct is not None
        else ""
    )
    return (
        f'<article class="{classes}">'
        f'<p class="kpi__libelle">{echapper(libelle)}</p>'
        f'<p class="kpi__valeur">{valeur_html}{bloc_unite}</p>'
        f"{bloc_note}{bloc_jauge}</article>"
    )


def tableau(colonnes: list[tuple[str, str]], lignes: list[str], *, classe: str = "") -> str:
    """Tableau dans un cadre défilant horizontalement sur mobile.

    Chaque colonne est un couple (libellé, type) : "nombre" pour un alignement à
    droite, "optionnelle" pour une colonne masquée sur petit écran.
    """
    if not lignes:
        return ""
    entetes = []
    for libelle, genre in colonnes:
        classes = _classes_genre(genre)
        attr_classe = f' class="{" ".join(classes)}"' if classes else ""
        entetes.append(f'<th scope="col"{attr_classe}>{echapper(libelle)}</th>')
    classe_table = f"tableau {classe}".strip()
    return (
        '<div class="tableau-cadre">'
        f'<table class="{classe_table}"><thead><tr>{"".join(entetes)}</tr></thead>'
        f"<tbody>{''.join(lignes)}</tbody></table></div>"
    )


def etat_vide(titre: str, texte: str, *, action: str = "") -> str:
    """État vide écrit proprement, avec une action facultative."""
    return (
        '<div class="etat-vide">'
        f"{icone('vide')}"
        f'<p class="etat-vide__titre">{echapper(titre)}</p>'
        f"<p>{texte}</p>"
        f"{action}</div>"
    )


def alerte(variante: str, titre: str, texte: str, *, role: str = "") -> str:
    """Bandeau d'alerte : info, succes, avertissement ou erreur."""
    nom_icone = {
        "erreur": "alerte",
        "avertissement": "alerte",
        "succes": "check",
        "info": "info",
    }.get(variante, "info")
    attr_role = f' role="{role}"' if role else ""
    return (
        f'<div class="alerte alerte--{variante}"{attr_role}>'
        f"{icone(nom_icone)}"
        f"<div><strong>{echapper(titre)}</strong><p>{texte}</p></div></div>"
    )


def onglets(
    groupe: str,
    elements: list[tuple[str, str, str | None, str]],
    *,
    etiquette: str,
) -> str:
    """Groupe d'onglets accessible. Chaque élément : (id, libellé, compteur, html)."""
    boutons = []
    panneaux = []
    for index, (ident, libelle, compteur, contenu) in enumerate(elements):
        actif = index == 0
        id_onglet = f"{groupe}-onglet-{ident}"
        id_panneau = f"{groupe}-panneau-{ident}"
        compteur_html = (
            f'<span class="compteur">{echapper(compteur)}</span>' if compteur is not None else ""
        )
        boutons.append(
            f'<button type="button" class="onglet" role="tab" id="{id_onglet}" '
            f'aria-controls="{id_panneau}" aria-selected="{"true" if actif else "false"}" '
            f'tabindex="{"0" if actif else "-1"}" data-onglet="{ident}">'
            f"{echapper(libelle)}{compteur_html}</button>"
        )
        cache = "" if actif else " hidden"
        panneaux.append(
            f'<section class="panneau-onglet" role="tabpanel" id="{id_panneau}" '
            f'aria-labelledby="{id_onglet}" data-panneau="{ident}"{cache}>{contenu}</section>'
        )
    return (
        f'<div data-onglets="{groupe}">'
        f'<div class="onglets" role="tablist" aria-label="{echapper(etiquette)}">'
        f"{''.join(boutons)}</div>{''.join(panneaux)}</div>"
    )


def graphique_debit(runs: list[RunSummary]) -> str:
    """Graphique SVG du débit (lignes lues par run), dessiné à la révélation."""
    serie = list(reversed(runs))

    def etiquette(run: RunSummary) -> str:
        """Date courte du run, ou son numéro s'il n'a pas démarré."""
        if run.started_at is None:
            return f"run #{run.id}"
        return run.started_at.strftime("%d/%m %H:%M")

    if not serie:
        return etat_vide(
            "Aucun débit à afficher",
            "Lancez un premier run pour voir le débit des lignes lues.",
        )
    valeurs = [max(run.volumes.read, 0) for run in serie]
    max_valeur = max(valeurs) or 1
    largeur, hauteur = 760, 216
    marge_g, marge_d, marge_h, marge_b = 48, 14, 18, 30
    zone_l = largeur - marge_g - marge_d
    zone_h = hauteur - marge_h - marge_b

    def abscisse(index: int) -> float:
        if len(serie) == 1:
            return marge_g + zone_l / 2
        return marge_g + (index * zone_l) / (len(serie) - 1)

    def ordonnee(valeur: int) -> float:
        return marge_h + zone_h - (valeur / max_valeur) * zone_h

    points = [(abscisse(i), ordonnee(valeur)) for i, valeur in enumerate(valeurs)]
    trace = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f} {y:.1f}" for i, (x, y) in enumerate(points))
    aire = (
        trace
        + f" L {points[-1][0]:.1f} {marge_h + zone_h:.1f} L {points[0][0]:.1f} {marge_h + zone_h:.1f} Z"
    )

    grille = []
    for fraction in (0.0, 0.5, 1.0):
        y = marge_h + zone_h - fraction * zone_h
        valeur_axe = nombre(round(max_valeur * fraction))
        grille.append(
            f'<line class="graphique__grille" x1="{marge_g}" y1="{y:.1f}" '
            f'x2="{largeur - marge_d}" y2="{y:.1f}"/>'
            f'<text class="graphique__axe" x="{marge_g - 8}" y="{y + 4:.1f}" '
            f'text-anchor="end">{echapper(valeur_axe)}</text>'
        )

    pastilles = []
    for i, (x, y) in enumerate(points):
        run = serie[i]
        date = etiquette(run)
        pastilles.append(
            f'<circle class="graphique__point" cx="{x:.1f}" cy="{y:.1f}" r="3.2" '
            f'tabindex="0"><title>Run #{run.id} — {echapper(nombre(run.volumes.read))} '
            f"ligne(s) lue(s) — {echapper(date)}</title></circle>"
        )

    premier = etiquette(serie[0])
    dernier = etiquette(serie[-1])
    periode = f"du {premier} au {dernier}" if len(serie) > 1 else f"run du {premier}"
    libelle_aria = (
        f"Débit des {len(serie)} derniers runs : {periode}, "
        f"maximum {nombre(max_valeur)} lignes lues."
    )
    maxima = max(range(len(valeurs)), key=lambda i: valeurs[i])
    svg = (
        f'<svg class="graphique" viewBox="0 0 {largeur} {hauteur}" role="img" '
        f'aria-label="{echapper(libelle_aria)}" preserveAspectRatio="xMidYMid meet">'
        "<defs>"
        '<linearGradient id="degrade-debit" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#ff7a2f" stop-opacity="0.32"/>'
        '<stop offset="100%" stop-color="#ff7a2f" stop-opacity="0"/>'
        "</linearGradient>"
        "</defs>"
        f"{''.join(grille)}"
        f'<path class="graphique__aire" d="{aire}"/>'
        f'<path class="graphique__trace" d="{trace}" pathLength="1"/>'
        f"{''.join(pastilles)}"
        "</svg>"
    )
    legende = (
        '<div class="graphique__legende">'
        "<span>" + echapper(premier) + "</span>"
        f"<span>Max #{serie[maxima].id} · {echapper(nombre(valeurs[maxima]))} lues</span>"
        f"<span>{echapper(dernier)}</span>"
        "</div>"
    )
    squelette = (
        '<div class="squelette-charge" aria-hidden="true">'
        '<div class="squelette squelette--courte"></div>'
        '<div class="squelette squelette--haute"></div>'
        '<div class="squelette-grille">'
        '<div class="squelette"></div><div class="squelette"></div>'
        '<div class="squelette"></div><div class="squelette"></div>'
        "</div></div>"
    )
    return f'<div class="graphique-cadre">{svg}{legende}{squelette}</div>'


def meta_liste(elements: list[tuple[str, str]]) -> str:
    """Liste de définitions pour les métadonnées d'un run ou d'une source."""
    if not elements:
        return ""
    items = "".join(
        f"<div><dt>{echapper(cle)}</dt><dd>{valeur}</dd></div>" for cle, valeur in elements
    )
    return f'<dl class="meta-liste">{items}</dl>'


def cellules_ligne(cellules: list[tuple[str, str]]) -> str:
    """Construit une ligne de tableau à partir de couples (html, genre)."""
    morceaux: list[str] = []
    for contenu, genre in cellules:
        classes = _classes_genre(genre)
        attr = f' class="{" ".join(classes)}"' if classes else ""
        morceaux.append(f"<td{attr}>{contenu}</td>")
    return f"<tr>{''.join(morceaux)}</tr>"


def _classes_genre(genre: str) -> list[str]:
    """Traduit un genre ("nombre", "optionnelle nombre"...) en classes CSS."""
    classes: list[str] = []
    if "nombre" in genre.split():
        classes.append("nombre")
    if "optionnelle" in genre.split():
        classes.append("col-optionnelle")
    return classes
