"""Vue d'impact (fichier, règle, contrat) et parcours visuel d'une donnée."""

from __future__ import annotations

from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.contracts import lister_contrats
from app.models import ImportFile, RejectedRecord
from app.quality.rules import REGLES, get_regle
from app.runs.impact import (
    ImpactContrat,
    ImpactFichier,
    ImpactRegle,
    impact_contrat,
    impact_fichier,
    impact_regle,
)
from app.runs.parcours import ParcoursDonnee
from app.ui.composants import (
    badge,
    cellules_ligne,
    etat_vide,
    meta_liste,
    nombre,
    onglets,
    tableau,
)
from app.ui.layout import page
from app.ui.theme import echapper, format_datetime

MAX_VENTES_AFFICHEES = 50


def nom_regle(code: str) -> str:
    """Libellé lisible d'une règle, ou son code."""
    regle = get_regle(code)
    return regle.libelle if regle is not None else code


def _etape_parcours(
    numero: int, titre: str, badge_html: str, details: list[tuple[str, str]], note: str = ""
) -> str:
    lignes = "".join(f"<dt>{echapper(cle)}</dt><dd>{valeur}</dd>" for cle, valeur in details)
    bloc_note = f'<p class="petit-texte" style="margin-top:0.7rem">{note}</p>' if note else ""
    return (
        '<div class="parcours-etape">'
        f'<div class="parcours-puce" aria-hidden="true">{numero:02d}</div>'
        '<div class="parcours-carte"><div class="parcours-titre">'
        f"<strong>{echapper(titre)}</strong>{badge_html}</div>"
        f'<dl class="parcours-details">{lignes}</dl>{bloc_note}</div></div>'
    )


def _fleche(label: str) -> str:
    return (
        '<div class="parcours-fleche" aria-hidden="true">'
        f"<span>↓</span><small>{echapper(label)}</small></div>"
    )


def _details_rejets(parcours: ParcoursDonnee) -> list[tuple[str, str]]:
    details: list[tuple[str, str]] = []
    for rejet in parcours.rejets:
        regle = get_regle(rejet.rule_code or "")
        libelle = regle.libelle if regle is not None else rejet.rule_code or "règle inconnue"
        details.append(
            (
                f"{rejet.rule_code or 'INCONNU'} — {libelle}",
                f"champ {echapper(rejet.field_name or '—')}, valeur « "
                f"{echapper(rejet.raw_value or 'vide')} » : {echapper(rejet.reason)}",
            )
        )
    return details or [("Rejet", "Aucun motif enregistré")]


def _etapes_scd2(parcours: ParcoursDonnee) -> tuple[str, str]:
    clients = "".join(
        "<li>"
        f"<strong>{echapper(version.customer_key)}</strong> v{version.version} — "
        f"{echapper(version.name or '—')}, {echapper(version.country or '—')} · "
        f"du {echapper(format_datetime(version.valid_from))} au "
        f"{echapper(format_datetime(version.valid_to))} "
        f"{'<span class="badge success">courante</span>' if version.is_current else ''}"
        "</li>"
        for version in parcours.client_versions
    )
    produits = "".join(
        "<li>"
        f"<strong>{echapper(version.product_key)}</strong> v{version.version} — "
        f"{echapper(version.name or '—')}, {echapper(version.category or '—')} · "
        f"du {echapper(format_datetime(version.valid_from))} au "
        f"{echapper(format_datetime(version.valid_to))} "
        f"{'<span class="badge success">courante</span>' if version.is_current else ''}"
        "</li>"
        for version in parcours.produit_versions
    )
    return (
        clients or '<li class="vide">Aucune version client.</li>',
        produits or '<li class="vide">Aucune version produit.</li>',
    )


def rendre_parcours(session: Session, parcours: ParcoursDonnee) -> str:
    """Écran de lignée visuelle : source → brut → validation → vente → SCD2."""
    del session
    titre_donnee = parcours.business_key or (
        f"ligne brute #{parcours.brut.id}" if parcours.brut is not None else "donnée inconnue"
    )
    etapes: list[str] = []

    if parcours.fichier is not None:
        fichier = parcours.fichier
        details = [
            ("Fichier", echapper(fichier.filename)),
            ("Importé le", echapper(format_datetime(fichier.imported_at))),
            ("Empreinte SHA-256", f"<code>{echapper(fichier.checksum_sha256[:16])}…</code>"),
            ("Statut d'import", badge(fichier.status)),
            ("Lignes lues", nombre(fichier.rows_read)),
        ]
        etapes.append(_etape_parcours(1, "Fichier source", "", details))
    else:
        etapes.append(
            _etape_parcours(
                1,
                "Fichier source",
                "",
                [("Fichier", "Non disponible")],
                "Le fichier d'origine n'est plus stocké (rétention ou lignée incomplète).",
            )
        )

    etapes.append(_fleche("import"))
    if parcours.brut is not None:
        brut = parcours.brut
        etapes.append(
            _etape_parcours(
                2,
                "Enregistrement brut",
                "",
                [
                    ("Identifiant", f"#{brut.id}"),
                    ("Ligne du fichier", str(brut.row_number)),
                    ("Empreinte de ligne", f"<code>{echapper(brut.row_checksum[:16])}…</code>"),
                    ("Reçu le", echapper(format_datetime(brut.created_at))),
                ],
            )
        )
    else:
        etapes.append(
            _etape_parcours(
                2,
                "Enregistrement brut",
                "",
                [("Enregistrement", "Supprimé")],
                "La ligne brute a été supprimée par la rétention.",
            )
        )

    etapes.append(_fleche("contrôle qualité"))
    if parcours.staged is not None:
        stage = parcours.staged
        avertissements = "".join(
            f"<li>{echapper(alerte.get('code', ''))} — {echapper(alerte.get('message', ''))}</li>"
            for alerte in stage.quality_warnings
        )
        details_stage = [
            ("Statut", '<span class="badge success">validée</span>'),
            ("Ligne", str(stage.row_number)),
            ("Type", echapper(stage.entity_type)),
            (
                "Run",
                f'<a href="/ui/runs/{stage.run_id}">#{stage.run_id}</a>'
                if stage.run_id is not None
                else "—",
            ),
        ]
        etapes.append(
            _etape_parcours(
                3,
                "Ligne validée",
                "",
                details_stage,
                f'Avertissements : <ul class="liste-simple">{avertissements}</ul>'
                if avertissements
                else "",
            )
        )
    elif parcours.rejets:
        etapes.append(
            _etape_parcours(
                3,
                "Ligne rejetée",
                '<span class="badge failed">rejetée</span>',
                _details_rejets(parcours),
                "Cette ligne n'est pas chargée dans la table métier. "
                "Corriger la source puis rejouer le fichier.",
            )
        )
    else:
        etapes.append(
            _etape_parcours(
                3,
                "Ligne transformée",
                "",
                [("Statut", "Donnée absente")],
                "Aucune ligne validée ni rejetée n'est enregistrée pour ce brut.",
            )
        )

    etapes.append(_fleche("chargement"))
    if parcours.sale is not None:
        vente = parcours.sale
        etapes.append(
            _etape_parcours(
                4,
                "Table métier — vente",
                '<span class="badge success">chargée</span>',
                [
                    ("Clé métier", f"<code>{echapper(vente.business_key)}</code>"),
                    ("Date de vente", vente.sale_date.isoformat()),
                    ("Quantité", str(vente.quantity)),
                    ("Prix unitaire", f"{echapper(vente.unit_price)} {echapper(vente.currency)}"),
                    ("Montant", f"{echapper(vente.amount)} {echapper(vente.currency)}"),
                    ("Chargé le", echapper(format_datetime(vente.loaded_at))),
                    (
                        "Run d'origine",
                        f'<a href="/ui/runs/{vente.run_id}">#{vente.run_id}</a>'
                        if vente.run_id is not None
                        else "—",
                    ),
                ],
            )
        )
    else:
        etapes.append(
            _etape_parcours(
                4,
                "Table métier — vente",
                "",
                [("Vente", "Aucune")],
                "Aucune vente n'est issue de cette donnée.",
            )
        )

    clients, produits = _etapes_scd2(parcours)
    etapes.append(_fleche("référentiels versionnés"))
    etapes.append(
        _etape_parcours(
            5,
            "Versions SCD2",
            "",
            [
                ("Clients", f'<ul class="liste-liens">{clients}</ul>'),
                ("Produits", f'<ul class="liste-liens">{produits}</ul>'),
            ],
        )
    )

    if parcours.run is not None:
        run = parcours.run
        pipeline_nom = parcours.pipeline.name if parcours.pipeline is not None else "—"
        bandeau = (
            '<div class="panneau"><p><strong>Run :</strong> '
            f'<a href="/ui/runs/{run.id}">#{run.id}</a> · '
            f"<strong>Pipeline :</strong> {echapper(pipeline_nom)} · "
            f"<strong>Statut :</strong> {badge(run.status)} · "
            f"<strong>Origine :</strong> {echapper(run.trigger_origin)}</p>"
            f'<p style="margin-top:0.4rem"><strong>Début :</strong> '
            f"{echapper(format_datetime(run.started_at))} · "
            f"<strong>Fin :</strong> {echapper(format_datetime(run.finished_at))}</p></div>"
        )
    else:
        bandeau = (
            '<div class="panneau">'
            + etat_vide("Run introuvable pour cette donnée.", "La lignée du run est incomplète.")
            + "</div>"
        )

    contenu = (
        '<div class="panneau">'
        + meta_liste(
            [
                ("Donnée suivie", f"<code>{echapper(titre_donnee)}</code>"),
            ]
        )
        + "</div>"
        f"{bandeau}"
        f'<div class="section" style="margin-top:1.5rem"><div class="parcours">{"".join(etapes)}</div></div>'
        '<div class="boutons" style="margin-top:1.5rem">'
        '<a class="btn btn--secondaire" href="/ui/runs">Historique des runs</a>'
        '<a class="btn btn--secondaire" href="/ui/impact">Vue d\'impact</a>'
        "</div>"
    )
    return page(
        "Parcours d'une donnée",
        contenu,
        actif="/ui/impact",
        surtitre="Lignée",
        sous_titre="Du fichier source à la version SCD2, avec le sens du flux et les informations utiles.",
    )


def _tableau_fichiers_impact(session: Session) -> str:
    fichiers = session.scalars(
        select(ImportFile).order_by(ImportFile.imported_at.desc()).limit(20)
    ).all()
    if not fichiers:
        return etat_vide("Aucun fichier importé.", "Lancez un run pour commencer.")
    lignes = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?file_id={fichier.id}">'
                    f"{echapper(fichier.filename)}</a>",
                    "",
                ),
                (echapper(format_datetime(fichier.imported_at)), "optionnelle"),
                (nombre(fichier.rows_read), "nombre"),
                (nombre(fichier.rows_inserted), "nombre"),
                (badge(fichier.status), ""),
            ]
        )
        for fichier in fichiers
    ]
    return tableau(
        [
            ("Fichier", ""),
            ("Importé le", "optionnelle"),
            ("Lues", "nombre"),
            ("Brutes", "nombre"),
            ("Statut", ""),
        ],
        lignes,
    )


def _tableau_regles_impact(session: Session) -> str:
    comptes = dict(
        session.execute(
            select(RejectedRecord.rule_code, func.count(RejectedRecord.id)).group_by(
                RejectedRecord.rule_code
            )
        ).all()
    )
    lignes = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?rule={quote(regle.code, safe="")}">'
                    f"{echapper(regle.code)}</a>",
                    "",
                ),
                (echapper(regle.libelle), ""),
                (
                    '<span class="badge failed">bloquante</span>'
                    if regle.bloquante
                    else '<span class="badge partial">avertissement</span>',
                    "optionnelle",
                ),
                (nombre(int(comptes.get(regle.code, 0) or 0)), "nombre"),
            ]
        )
        for regle in REGLES
    ]
    return tableau(
        [("Code", ""), ("Règle", ""), ("Sévérité", "optionnelle"), ("Rejets observés", "nombre")],
        lignes,
        classe="tableau--compact",
    )


def _tableau_contrats_impact() -> str:
    contrats = lister_contrats()
    if not contrats:
        return etat_vide("Aucun contrat de données déclaré.", "Ajoutez un fichier dans contracts/.")
    lignes = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?contract={quote(entite, safe="")}">'
                    f"{echapper(entite)}</a>",
                    "",
                ),
                (nombre(len(versions)), "nombre"),
                (f"v{versions[-1][0]}", ""),
            ]
        )
        for entite, versions in sorted(contrats.items())
    ]
    return tableau(
        [("Contrat", ""), ("Versions", "nombre"), ("Dernière", "")],
        lignes,
        classe="tableau--compact",
    )


def _impact_fichier_html(session: Session, impact: ImpactFichier) -> str:
    del session
    fichier = impact.fichier
    runs = [
        cellules_ligne(
            [
                (f'<a class="lien-run" href="/ui/runs/{run.id}">#{run.id}</a>', ""),
                (badge(run.status), ""),
                (echapper(run.trigger_origin), "optionnelle"),
                (echapper(format_datetime(run.started_at)), "optionnelle"),
            ]
        )
        for run in impact.runs
    ]
    tableau_runs = (
        tableau(
            [("Run", ""), ("Statut", ""), ("Origine", "optionnelle"), ("Début", "optionnelle")],
            runs,
        )
        if impact.runs
        else etat_vide("Aucun run lié à ce fichier.", "Ce fichier n'est rattaché à aucun run.")
    )
    rejets = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?rule={quote(code, safe="")}">'
                    f"{echapper(code)}</a>",
                    "",
                ),
                (echapper(nom_regle(code)), ""),
                (nombre(nb), "nombre"),
            ]
        )
        for code, nb in impact.rejets_par_regle
    ]
    tableau_rejets = (
        tableau([("Règle", ""), ("Libellé", ""), ("Lignes rejetées", "nombre")], rejets)
        if impact.rejets_par_regle
        else etat_vide(
            "Aucune ligne rejetée pour ce fichier.", "Toutes les lignes ont passé les contrôles."
        )
    )
    ventes = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/sales/{quote(vente.business_key, safe="")}/lineage">'
                    f"{echapper(vente.business_key)}</a>",
                    "",
                ),
                (f"{echapper(vente.amount)} {echapper(vente.currency)}", "nombre"),
                (vente.sale_date.isoformat(), "optionnelle"),
            ]
        )
        for vente in impact.ventes
    ]
    tableau_ventes = (
        tableau([("Vente", ""), ("Montant", "nombre"), ("Date", "optionnelle")], ventes)
        if impact.ventes
        else etat_vide("Aucune vente issue de ce fichier.", "Aucune vente chargée pour ce run.")
    )
    note = (
        f'<p class="petit-texte">Affichage limité à {MAX_VENTES_AFFICHEES} ventes '
        f"({nombre(impact.nb_ventes)} au total).</p>"
        if impact.nb_ventes > MAX_VENTES_AFFICHEES
        else ""
    )
    return (
        '<div class="panneau">'
        + meta_liste(
            [
                ("Fichier", echapper(fichier.filename)),
                ("Empreinte", f"<code>{echapper(fichier.checksum_sha256[:16])}…</code>"),
                ("Importé le", echapper(format_datetime(fichier.imported_at))),
                ("Lignes brutes", nombre(impact.nb_bruts)),
                ("Lignes validées", nombre(impact.nb_valides)),
                ("Ventes liées", nombre(impact.nb_ventes)),
            ]
        )
        + "</div>"
        '<div class="section"><div class="section__entete"><h2>Runs concernés</h2></div>'
        f"{tableau_runs}</div>"
        '<div class="section"><div class="section__entete"><h2>Lignes rejetées par règle</h2></div>'
        f"{tableau_rejets}</div>"
        f'<div class="section"><div class="section__entete"><h2>Ventes issues de ce fichier '
        f"({nombre(impact.nb_ventes)})</h2></div>{tableau_ventes}{note}</div>"
        '<div class="alerte alerte--info" style="margin-top:1.5rem"><div>'
        "<strong>Si je rejoue ce fichier :</strong> les ventes déjà chargées ne sont pas "
        "dupliquées (clé métier + empreinte). Les lignes rejetées restent à corriger "
        "dans la source.</div></div>"
    )


def _impact_regle_html(session: Session, impact: ImpactRegle) -> str:
    del session
    fichiers = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?file_id={fichier.id}">'
                    f"{echapper(fichier.filename)}</a>",
                    "",
                ),
                (echapper(format_datetime(fichier.imported_at)), "optionnelle"),
                (nombre(nb), "nombre"),
            ]
        )
        for fichier, nb in impact.fichiers
    ]
    tableau_fichiers = (
        tableau([("Fichier", ""), ("Importé le", "optionnelle"), ("Rejets", "nombre")], fichiers)
        if impact.fichiers
        else etat_vide("Aucun fichier touché.", "Aucun rejet de cette règle n'a été observé.")
    )
    exemples = [
        cellules_ligne(
            [
                (f"<strong>#{rejet.id}</strong>", ""),
                (str(rejet.row_number) if rejet.row_number is not None else "—", "nombre"),
                (f"<code>{echapper(rejet.field_name or '—')}</code>", ""),
                (f"<code>{echapper(rejet.raw_value or 'vide')}</code>", ""),
                (echapper(rejet.reason), ""),
                (
                    f'<span class="badge {"success" if rejet.raw_record_id else "pending"}">'
                    f"{'lignée disponible' if rejet.raw_record_id else 'brut supprimé'}</span>",
                    "optionnelle",
                ),
            ]
        )
        for rejet in impact.rejets
    ]
    tableau_rejets = (
        tableau(
            [
                ("Rejet", ""),
                ("Ligne", "nombre"),
                ("Champ", ""),
                ("Valeur", ""),
                ("Motif", ""),
                ("Lignée", "optionnelle"),
            ],
            exemples,
            classe="tableau--compact",
        )
        if impact.rejets
        else etat_vide(
            "Aucun rejet enregistré pour cette règle.", "Rien à corriger pour cette règle."
        )
    )
    return (
        '<div class="panneau">'
        + meta_liste(
            [
                ("Règle", f"{echapper(impact.code)} — {echapper(impact.libelle)}"),
                ("Sévérité", echapper(impact.severite)),
                ("Rejets", nombre(impact.nb_rejets)),
                ("Fichiers touchés", nombre(len(impact.fichiers))),
                ("Runs", nombre(impact.nb_runs)),
                ("Ventes des runs concernés", nombre(impact.nb_ventes)),
            ]
        )
        + "</div>"
        '<div class="section"><div class="section__entete"><h2>Fichiers touchés</h2></div>'
        f"{tableau_fichiers}</div>"
        '<div class="section"><div class="section__entete">'
        f"<h2>Exemples de lignes rejetées</h2></div>{tableau_rejets}</div>"
        '<div class="alerte alerte--info" style="margin-top:1.5rem"><div>'
        "<strong>Si je corrige cette règle :</strong> seules les lignes rejetées par cette règle "
        "changent de sort. Les ventes déjà chargées restent identiques tant que la source "
        "n'est pas rejouée.</div></div>"
    )


def _impact_contrat_html(impact: ImpactContrat) -> str:
    contrat = impact.contrat
    ecarts = [
        cellules_ligne(
            [
                (echapper(ecart.categorie), ""),
                (echapper(ecart.champ), ""),
                (
                    f'<span class="badge {"failed" if ecart.gravite == "bloquante" else "partial"}">'
                    f"{echapper(ecart.gravite)}</span>",
                    "optionnelle",
                ),
                (nombre(ecart.nombre), "nombre"),
                (echapper(ecart.message), "optionnelle"),
                (echapper(", ".join(ecart.fichiers[:3])), "optionnelle"),
            ]
        )
        for ecart in impact.ecarts
    ]
    tableau_ecarts = (
        tableau(
            [
                ("Catégorie", ""),
                ("Champ", ""),
                ("Gravité", "optionnelle"),
                ("Nombre", "nombre"),
                ("Message", "optionnelle"),
                ("Fichiers", "optionnelle"),
            ],
            ecarts,
            classe="tableau--compact",
        )
        if impact.ecarts
        else etat_vide(
            f"Aucun écart observé sur les {impact.fichiers_analyses} fichier(s) analysé(s).",
            "Les fichiers analysés respectent le contrat.",
        )
    )
    regles = [
        cellules_ligne(
            [
                (
                    f'<a class="lien-run" href="/ui/impact?rule={quote(code, safe="")}">'
                    f"{echapper(code)}</a>",
                    "",
                ),
                (echapper(libelle), ""),
                (nombre(nb), "nombre"),
            ]
        )
        for code, libelle, nb in impact.regles_liees
    ]
    tableau_regles = (
        tableau([("Règle", ""), ("Libellé", ""), ("Rejets observés", "nombre")], regles)
        if impact.regles_liees
        else etat_vide(
            "Aucune règle qualité liée à ce contrat.", "Aucune règle ne référence ce contrat."
        )
    )
    return (
        '<div class="panneau">'
        + meta_liste(
            [
                ("Contrat", f"{echapper(contrat.contract)} v{echapper(contrat.version)}"),
                ("Entité", echapper(contrat.entity)),
                ("Fichiers analysés", nombre(impact.fichiers_analyses)),
                ("Lignes analysées", nombre(impact.lignes_analysees)),
                ("Écarts distincts", nombre(len(impact.ecarts))),
            ]
        )
        + f'<p class="petit-texte" style="margin-top:0.7rem">{echapper(contrat.description or "")}</p>'
        "</div>"
        '<div class="section"><div class="section__entete"><h2>Écarts de dérive observés</h2></div>'
        f"{tableau_ecarts}</div>"
        '<div class="section"><div class="section__entete">'
        f"<h2>Règles qualité liées au contrat</h2></div>{tableau_regles}</div>"
        '<div class="alerte alerte--info" style="margin-top:1.5rem"><div>'
        "<strong>Si je change ce contrat :</strong> les fichiers dont les colonnes ou les valeurs "
        "ne respectent plus les règles du contrat seront signalés en dérive. Les ventes déjà "
        "chargées ne sont pas modifiées ; un rejeu est nécessaire pour appliquer un nouveau "
        "contrat.</div></div>"
    )


def rendre_impact(
    session: Session,
    *,
    file_id: int | None = None,
    rule: str | None = None,
    contract: str | None = None,
) -> str | None:
    """Vue d'impact d'un fichier, d'une règle ou d'un contrat."""
    if file_id is not None:
        impact = impact_fichier(session, file_id)
        if impact is None:
            return None
        contenu = _impact_fichier_html(session, impact)
        titre = f"Impact du fichier — {impact.fichier.filename}"
        surtitre = "Impact / fichier"
        sous_titre = "Runs, rejets et ventes concernés par ce fichier importé."
    elif rule is not None:
        impact_regle_donnees = impact_regle(session, rule.strip().upper())
        if impact_regle_donnees is None:
            return None
        contenu = _impact_regle_html(session, impact_regle_donnees)
        titre = f"Impact de la règle {impact_regle_donnees.code}"
        surtitre = "Impact / règle"
        sous_titre = "Lignes rejetées, fichiers touchés et ventes des runs concernés."
    elif contract is not None:
        impact_contrat_donnees = impact_contrat(session, contract.strip())
        if impact_contrat_donnees is None:
            return None
        contenu = _impact_contrat_html(impact_contrat_donnees)
        titre = f"Impact du contrat {impact_contrat_donnees.contrat.contract}"
        surtitre = "Impact / contrat"
        sous_titre = "Écarts de dérive observés et règles qualité liées."
    else:
        catalogue = onglets(
            "impact",
            [
                (
                    "fichiers",
                    "Fichiers",
                    None,
                    '<h2 style="margin-bottom:0.8rem">Par fichier importé</h2>'
                    + f'<div class="panneau">{_tableau_fichiers_impact(session)}</div>',
                ),
                (
                    "regles",
                    "Règles qualité",
                    None,
                    '<h2 style="margin-bottom:0.8rem">Par règle qualité</h2>'
                    + f'<div class="panneau">{_tableau_regles_impact(session)}</div>',
                ),
                (
                    "contrats",
                    "Contrats",
                    None,
                    '<h2 style="margin-bottom:0.8rem">Par contrat de données</h2>'
                    + f'<div class="panneau">{_tableau_contrats_impact()}</div>',
                ),
            ],
            etiquette="Catalogue de la vue d'impact",
        )
        contenu = (
            '<div class="panneau panneau--accent" style="margin-bottom:1.25rem">'
            "<p>Cette page répond à trois questions : <strong>si je rejoue un fichier</strong>, "
            "<strong>si je corrige une règle</strong> ou <strong>si je change un contrat</strong>, "
            "quelles données ou quelles ventes sont concernées ?</p></div>"
            f"{catalogue}"
        )
        titre = "Vue d'impact"
        surtitre = "Impact"
        sous_titre = "Fichiers, règles et contrats : voir ce qui serait touché avant d'agir."
    return page(titre, contenu, actif="/ui/impact", surtitre=surtitre, sous_titre=sous_titre)
