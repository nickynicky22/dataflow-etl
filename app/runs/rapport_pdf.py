"""Rapport qualité exportable en PDF, lisible par une personne non technique.

Le document contient une page de résumé en langage simple, les chiffres clés
expliqués, un glossaire, les rejets détaillés avec exemples, deux graphiques,
la lignée simple des ventes et une conclusion avec des actions concrètes.
La mise en page tient dans une page A4 à l'impression, avec en-tête, pied de
page, date et numérotation (``Page X / Y``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as canvas_module
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ImportFile, Pipeline, PipelineRun, RejectedRecord, Sale
from app.runs.lignee import lignee_vente
from app.runs.suivi import volumes_run

MAX_EXEMPLES = 12
MAX_LIGNEES = 10

BLEU = colors.HexColor("#1f5f8b")
BLEU_FONCE = colors.HexColor("#14273a")
GRIS = colors.HexColor("#5b6b7b")
BORD = colors.HexColor("#dde3ea")
FOND = colors.HexColor("#f4f6f9")
ROUGE = colors.HexColor("#a42b2b")

GLOSSAIRE: tuple[tuple[str, str], ...] = (
    (
        "Run",
        "Une exécution complète du pipeline : lecture du fichier, contrôle, puis chargement.",
    ),
    (
        "Ligne brute",
        "Une ligne du fichier telle qu'elle a été reçue, sans correction.",
    ),
    (
        "Ligne validée",
        "Une ligne qui respecte toutes les règles et qui passe à l'étape suivante.",
    ),
    (
        "Rejet",
        "Une ligne écartée parce qu'au moins une règle n'était pas respectée.",
    ),
    (
        "Règle qualité",
        "Un contrôle automatique, par exemple : la quantité doit être positive.",
    ),
    (
        "Lignée",
        "Le chemin d'une donnée : de la vente finale jusqu'au fichier d'origine.",
    ),
    (
        "SCD2",
        "Un historique des fiches clients et produits : chaque changement crée une version.",
    ),
)


class _CanvasNumerote(canvas_module.Canvas):  # type: ignore[misc]
    """Canvas qui écrit « Page X / Y » une fois le nombre total de pages connu."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._etats: list[dict[str, Any]] = []
        self._date = datetime.now(UTC).strftime("%d/%m/%Y")
        super().__init__(*args, **kwargs)

    def showPage(self) -> None:
        self._etats.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._etats)
        for etat in self._etats:
            self.__dict__.update(etat)
            self._pied_de_page(total)
            canvas_module.Canvas.showPage(self)
        canvas_module.Canvas.save(self)

    def _pied_de_page(self, total: int) -> None:
        largeur, _ = A4
        self.setFont("Helvetica", 7.5)
        self.setFillColor(GRIS)
        self.drawString(20 * mm, 12 * mm, f"DataFlow ETL — rapport généré le {self._date}")
        self.drawRightString(largeur - 20 * mm, 12 * mm, f"Page {self._pageNumber} / {total}")
        self.setStrokeColor(BORD)
        self.setLineWidth(0.4)
        self.line(20 * mm, 15 * mm, largeur - 20 * mm, 15 * mm)


def _entete(canvas: Any, doc: Any) -> None:
    """Dessine l'en-tête de chaque page."""
    del doc
    largeur, hauteur = A4
    canvas.saveState()
    canvas.setFillColor(BLEU_FONCE)
    canvas.rect(0, hauteur - 18 * mm, largeur, 18 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(20 * mm, hauteur - 11 * mm, "DataFlow ETL")
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(
        largeur - 20 * mm, hauteur - 11 * mm, "Rapport qualité — document de suivi"
    )
    canvas.restoreState()


@dataclass
class _Styles:
    titre: ParagraphStyle
    sous_titre: ParagraphStyle
    h1: ParagraphStyle
    h2: ParagraphStyle
    corps: ParagraphStyle
    petit: ParagraphStyle
    cellule: ParagraphStyle
    entete: ParagraphStyle
    note: ParagraphStyle = field(init=False)

    def __post_init__(self) -> None:
        base = getSampleStyleSheet()
        self.note = ParagraphStyle(
            "note", parent=base["BodyText"], fontSize=8, leading=10, textColor=GRIS
        )


def _styles() -> _Styles:
    base = getSampleStyleSheet()
    return _Styles(
        titre=ParagraphStyle("titre", parent=base["Title"], fontSize=20, leading=24, spaceAfter=4),
        sous_titre=ParagraphStyle(
            "sous_titre", parent=base["BodyText"], fontSize=10, leading=14, textColor=GRIS
        ),
        h1=ParagraphStyle(
            "h1", parent=base["Heading1"], fontSize=14, leading=17, spaceBefore=10, spaceAfter=6
        ),
        h2=ParagraphStyle(
            "h2", parent=base["Heading2"], fontSize=11, leading=14, spaceBefore=8, spaceAfter=4
        ),
        corps=ParagraphStyle(
            "corps", parent=base["BodyText"], fontSize=9.5, leading=13, spaceAfter=4
        ),
        petit=ParagraphStyle(
            "petit", parent=base["BodyText"], fontSize=8, leading=10.5, textColor=GRIS
        ),
        cellule=ParagraphStyle("cellule", parent=base["BodyText"], fontSize=8, leading=10),
        entete=ParagraphStyle(
            "entete",
            parent=base["BodyText"],
            fontSize=8,
            leading=10,
            textColor=colors.white,
            fontName="Helvetica-Bold",
        ),
    )


def _p(texte: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(texte)), style)


def _nombre(valeur: int | float) -> str:
    return f"{int(valeur):,}".replace(",", " ")


def _pourcentage(valeur: float) -> str:
    return f"{valeur * 100:.1f} %".replace(".", ",")


def _date(valeur: datetime | None) -> str:
    if valeur is None:
        return "date inconnue"
    return valeur.strftime("%d/%m/%Y à %H:%M UTC")


def _tableau(
    donnees: list[list[Any]],
    largeurs: list[float],
    *,
    entete: bool = True,
) -> Table:
    table = Table(donnees, colWidths=largeurs, repeatRows=1 if entete else 0)
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, BORD),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if entete:
        style.append(("BACKGROUND", (0, 0), (-1, 0), BLEU))
    for index in range(1 if entete else 0, len(donnees)):
        if index % 2 == 0:
            style.append(("BACKGROUND", (0, index), (-1, index), FOND))
    table.setStyle(TableStyle(style))
    return table


def _graphique(titre: str, noms: list[str], valeurs: list[int], couleur: Any) -> Drawing:
    """Construit un graphique à barres simple, lisible à l'impression."""
    dessin = Drawing(480, 170)
    graphique = VerticalBarChart()
    graphique.x = 40
    graphique.y = 45
    graphique.width = 420
    graphique.height = 105
    graphique.data = [valeurs]
    graphique.categoryAxis.categoryNames = noms
    graphique.categoryAxis.labels.fontSize = 8
    graphique.categoryAxis.labels.dy = -8
    graphique.valueAxis.labels.fontSize = 7.5
    graphique.valueAxis.valueMin = 0
    maximum = max(valeurs) if valeurs else 0
    graphique.valueAxis.valueMax = max(1, int(maximum * 1.2))
    graphique.valueAxis.valueStep = max(1, int(maximum / 5) or 1)
    graphique.bars[0].fillColor = couleur
    graphique.bars[0].strokeColor = colors.white
    graphique.barWidth = 0.55
    graphique.barLabels.fontSize = 7
    graphique.barLabels.nudge = 6
    graphique.valueAxis.gridStrokeColor = BORD
    graphique.valueAxis.visibleGrid = True
    dessin.add(graphique)
    dessin.add(String(8, 156, titre, fontSize=10, fillColor=BLEU_FONCE, fontName="Helvetica-Bold"))
    return dessin


def _json_dict(valeur: Any) -> dict[str, Any]:
    return valeur if isinstance(valeur, dict) else {}


def _exemples_rejets(session: Session, run_id: int) -> dict[str, RejectedRecord]:
    exemples: dict[str, RejectedRecord] = {}
    rejets = session.scalars(
        select(RejectedRecord).where(RejectedRecord.run_id == run_id).order_by(RejectedRecord.id)
    ).all()
    for rejet in rejets:
        code = rejet.rule_code or "INCONNU"
        if code not in exemples and rejet.field_name is not None:
            exemples[code] = rejet
    return exemples


def _actions_a_faire(
    run: PipelineRun,
    volumes: Any,
    rapport: dict[str, Any],
    exemples: dict[str, RejectedRecord],
) -> list[str]:
    actions: list[str] = []
    if run.status != "success":
        actions.append(
            "Corriger la cause de l'échec indiquée dans ce rapport, puis relancer le run."
        )
    by_rule = _json_dict(rapport.get("by_rule"))
    plus_frequent: tuple[str, dict[str, Any]] | None = None
    for code, valeurs in by_rule.items():
        if not isinstance(valeurs, dict) or int(valeurs.get("count", 0) or 0) <= 0:
            continue
        if plus_frequent is None or int(valeurs.get("count", 0)) > int(
            plus_frequent[1].get("count", 0)
        ):
            plus_frequent = (code, valeurs)
    if plus_frequent is not None:
        code, valeurs = plus_frequent
        exemple = exemples.get(code)
        detail = f" ({exemple.field_name} = {exemple.raw_value!r})" if exemple is not None else ""
        actions.append(
            f"Corriger en priorité la règle {code} — {valeurs.get('label', '')} : "
            f"{_nombre(int(valeurs.get('count', 0)))} ligne(s) rejetée(s){detail}."
        )
    taux = float(rapport.get("rejection_rate", 0) or 0)
    if taux > 0.2:
        actions.append(
            "Prévenir l'équipe qui produit le fichier : plus d'une ligne sur cinq est écartée."
        )
    if int(rapport.get("warnings_count", 0) or 0) > 0:
        actions.append(
            "Vérifier les avertissements de format (dates ou devises) : ils ne bloquent pas "
            "le chargement mais indiquent une source à améliorer."
        )
    if volumes.valid > 0:
        actions.append("Comparer ce rapport au précédent pour suivre la tendance du taux de rejet.")
    actions.append("Archiver ce document comme preuve du contrôle qualité de ce run.")
    return actions


def _resume_simple(
    run: PipelineRun,
    pipeline_nom: str,
    fichier: ImportFile | None,
    volumes: Any,
    rapport: dict[str, Any],
) -> list[str]:
    nom_fichier = fichier.filename if fichier is not None else "le fichier source"
    phrases = [
        (
            "Ce que fait le pipeline : il lit un fichier de ventes, vérifie chaque ligne "
            "avec des règles automatiques, écarte les lignes incorrectes avec un motif, "
            "puis écrit les lignes conformes dans la base de données."
        ),
        (
            f"Ce qui s'est passé : le pipeline « {pipeline_nom} » a lu {nom_fichier} le "
            f"{_date(run.started_at)}. Il a accepté {_nombre(volumes.valid)} ligne(s) sur "
            f"{_nombre(volumes.read)} et en a écarté {_nombre(volumes.rejected)}."
        ),
    ]
    if run.status == "success":
        phrases.append(
            f"Ce qui va bien : le run s'est terminé correctement et "
            f"{_nombre(volumes.loaded)} ligne(s) ont été chargées sans doublon."
        )
    else:
        phrases.append(
            "Ce qui pose problème : le run ne s'est pas terminé correctement. "
            f"Message enregistré : {run.error_message or 'aucun détail disponible'}."
        )
    taux = float(rapport.get("rejection_rate", 0) or 0)
    if volumes.rejected == 0:
        phrases.append("Ce qui pose problème : aucun. Aucune ligne n'a été écartée.")
    elif taux > 0.2:
        phrases.append(
            f"Ce qui pose problème : {_pourcentage(taux)} des lignes ont été écartées. "
            "C'est élevé : la source doit être corrigée en priorité."
        )
    else:
        phrases.append(
            f"Ce qui pose problème : {_pourcentage(taux)} des lignes ont été écartées. "
            "Le niveau reste modéré, mais les règles ci-dessous méritent une vérification."
        )
    return phrases


def generer_rapport_pdf(session: Session, run_id: int) -> bytes | None:
    """Génère le rapport PDF d'un run ; renvoie ``None`` si le run est absent."""
    run = session.get(PipelineRun, run_id)
    if run is None:
        return None
    pipeline = session.get(Pipeline, run.pipeline_id)
    pipeline_nom = pipeline.name if pipeline is not None else f"pipeline #{run.pipeline_id}"
    fichier = session.scalar(
        select(ImportFile).where(ImportFile.run_id == run.id).order_by(ImportFile.id)
    )
    volumes = volumes_run(session, run)
    rapport = _json_dict(run.quality_report)
    chargement = _json_dict(run.load_report)
    styles = _styles()
    exemples = _exemples_rejets(session, run.id)
    by_rule = _json_dict(rapport.get("by_rule"))
    by_field = _json_dict(rapport.get("by_field"))

    histoire: list[Any] = [
        _p("Rapport qualité du run", styles.titre),
        _p(
            f"Run #{run.id} · Pipeline « {pipeline_nom} » · {_date(run.started_at)}",
            styles.sous_titre,
        ),
        Spacer(1, 8),
        _p("Résumé en langage simple", styles.h1),
    ]
    for phrase in _resume_simple(run, pipeline_nom, fichier, volumes, rapport):
        histoire.append(_p(phrase, styles.corps))

    # Chiffres clés, chacun expliqué en une phrase.
    histoire.append(_p("Les chiffres clés, expliqués", styles.h1))
    lignes_chiffres: list[list[Any]] = [
        [
            _p("Indicateur", styles.entete),
            _p("Valeur", styles.entete),
            _p("Ce que cela veut dire", styles.entete),
        ],
        [
            _p("Lignes lues", styles.cellule),
            _p(_nombre(volumes.read), styles.cellule),
            _p("Toutes les lignes du fichier qui ont été ouvertes.", styles.cellule),
        ],
        [
            _p("Lignes validées", styles.cellule),
            _p(_nombre(volumes.valid), styles.cellule),
            _p(
                "Lignes qui respectent toutes les règles ; elles passent à l'étape suivante.",
                styles.cellule,
            ),
        ],
        [
            _p("Lignes rejetées", styles.cellule),
            _p(_nombre(volumes.rejected), styles.cellule),
            _p(
                "Lignes écartées parce qu'au moins une règle n'était pas respectée.",
                styles.cellule,
            ),
        ],
        [
            _p("Lignes chargées", styles.cellule),
            _p(_nombre(volumes.loaded), styles.cellule),
            _p(
                "Lignes écrites dans la base de ventes, sans créer de doublon.",
                styles.cellule,
            ),
        ],
        [
            _p("Taux de rejet", styles.cellule),
            _p(_pourcentage(float(rapport.get("rejection_rate", 0) or 0)), styles.cellule),
            _p("Part des lignes lues qui ont été écartées (rejetées ÷ lues).", styles.cellule),
        ],
    ]
    histoire.append(_tableau(lignes_chiffres, [70, 55, 340]))

    # Glossaire.
    histoire.append(_p("Glossaire des termes employés", styles.h1))
    lignes_glossaire: list[list[Any]] = [
        [_p("Terme", styles.entete), _p("Définition courte", styles.entete)]
    ]
    for terme, definition in GLOSSAIRE:
        lignes_glossaire.append([_p(terme, styles.cellule), _p(definition, styles.cellule)])
    histoire.append(_tableau(lignes_glossaire, [95, 370]))

    # Graphiques.
    histoire.append(_p("Deux graphiques pour voir l'essentiel", styles.h1))
    histoire.append(
        _graphique(
            "Volumes du run (nombre de lignes)",
            ["Lues", "Validées", "Rejetées", "Chargées"],
            [volumes.read, volumes.valid, volumes.rejected, volumes.loaded],
            BLEU,
        )
    )
    top_regles = sorted(
        (
            (str(code), int(valeurs.get("count", 0) or 0))
            for code, valeurs in by_rule.items()
            if isinstance(valeurs, dict) and int(valeurs.get("count", 0) or 0) > 0
        ),
        key=lambda paire: paire[1],
        reverse=True,
    )[:6]
    if top_regles:
        histoire.append(
            _graphique(
                "Rejets par règle (les plus fréquentes)",
                [code for code, _ in top_regles],
                [nombre for _, nombre in top_regles],
                ROUGE,
            )
        )
    else:
        histoire.append(_p("Aucun rejet : pas de graphique par règle.", styles.petit))

    # Rejets détaillés.
    histoire.append(_p("Rejets détaillés par règle", styles.h1))
    if top_regles:
        lignes_regles: list[list[Any]] = [
            [
                _p("Code", styles.entete),
                _p("Règle", styles.entete),
                _p("Sévérité", styles.entete),
                _p("Rejets", styles.entete),
                _p("Taux", styles.entete),
            ]
        ]
        for code, _ in top_regles:
            valeurs = _json_dict(by_rule.get(code))
            lignes_regles.append(
                [
                    _p(code, styles.cellule),
                    _p(valeurs.get("label", ""), styles.cellule),
                    _p(valeurs.get("severity", ""), styles.cellule),
                    _p(_nombre(int(valeurs.get("count", 0) or 0)), styles.cellule),
                    _p(_pourcentage(float(valeurs.get("rate", 0) or 0)), styles.cellule),
                ]
            )
        histoire.append(_tableau(lignes_regles, [45, 235, 65, 50, 50]))
        histoire.append(Spacer(1, 6))
        histoire.append(_p("Exemples de lignes fautives, avec le motif en clair", styles.h2))
        for code, _ in top_regles[:MAX_EXEMPLES]:
            exemple = exemples.get(code)
            valeurs = _json_dict(by_rule.get(code))
            if exemple is None:
                histoire.append(
                    _p(
                        f"{code} — {valeurs.get('label', '')} : "
                        f"{_nombre(int(valeurs.get('count', 0) or 0))} rejet(s), "
                        "aucun exemple de ligne disponible.",
                        styles.corps,
                    )
                )
                continue
            histoire.append(
                _p(
                    f"{code} — {valeurs.get('label', '')} : ligne "
                    f"{exemple.row_number if exemple.row_number is not None else '—'}, "
                    f"champ « {exemple.field_name} », valeur "
                    f"« {exemple.raw_value if exemple.raw_value is not None else 'vide'} ». "
                    f"Motif : {exemple.reason}",
                    styles.corps,
                )
            )
    else:
        histoire.append(_p("Aucune ligne rejetée pour ce run.", styles.corps))

    histoire.append(_p("Rejets par champ", styles.h1))
    if by_field:
        lignes_champs: list[list[Any]] = [
            [
                _p("Champ", styles.entete),
                _p("Rejets", styles.entete),
                _p("Taux", styles.entete),
            ]
        ]
        for champ, valeurs in sorted(by_field.items()):
            if not isinstance(valeurs, dict):
                continue
            lignes_champs.append(
                [
                    _p(valeurs.get("field", champ), styles.cellule),
                    _p(_nombre(int(valeurs.get("count", 0) or 0)), styles.cellule),
                    _p(_pourcentage(float(valeurs.get("rate", 0) or 0)), styles.cellule),
                ]
            )
        histoire.append(_tableau(lignes_champs, [200, 70, 70]))
    else:
        histoire.append(_p("Aucun rejet par champ.", styles.corps))

    # Lignée simple des ventes.
    histoire.append(_p("D'où vient chaque donnée (lignée simple)", styles.h1))
    ventes = session.scalars(
        select(Sale).where(Sale.run_id == run.id).order_by(Sale.id).limit(MAX_LIGNEES)
    ).all()
    if ventes:
        lignes_lignee: list[list[Any]] = [
            [
                _p("Vente (clé métier)", styles.entete),
                _p("Montant", styles.entete),
                _p("Ligne brute", styles.entete),
                _p("Fichier source", styles.entete),
            ]
        ]
        for vente in ventes:
            lignee = lignee_vente(session, vente.business_key) or {}
            brut = _json_dict(lignee.get("raw_record"))
            source = _json_dict(lignee.get("source_file"))
            lignes_lignee.append(
                [
                    _p(vente.business_key, styles.cellule),
                    _p(f"{vente.amount} {vente.currency}", styles.cellule),
                    _p(
                        f"ligne {brut.get('row_number', '—')} · "
                        f"empreinte {str(brut.get('row_checksum', '—'))[:12]}",
                        styles.cellule,
                    ),
                    _p(
                        f"{source.get('filename', '—')} · "
                        f"empreinte {str(source.get('checksum_sha256', '—'))[:12]}",
                        styles.cellule,
                    ),
                ]
            )
        histoire.append(_tableau(lignes_lignee, [145, 80, 110, 130]))
        if len(ventes) >= MAX_LIGNEES:
            histoire.append(
                _p(
                    f"Tableau limité aux {MAX_LIGNEES} premières ventes du run.",
                    styles.petit,
                )
            )
    else:
        histoire.append(_p("Aucune vente chargée par ce run.", styles.corps))

    # Conclusion et actions concrètes.
    histoire.append(_p("Conclusion et actions concrètes", styles.h1))
    for action in _actions_a_faire(run, volumes, rapport, exemples):
        histoire.append(_p(f"• {action}", styles.corps))
    histoire.append(Spacer(1, 8))
    histoire.append(
        _p(
            "Statut du run : "
            f"{run.status} · Lignes chargées : {_nombre(volumes.loaded)} · "
            f"Lots en échec : {len(_json_dict(chargement).get('failed_batches') or [])}",
            styles.note,
        )
    )

    tampon = BytesIO()
    document = BaseDocTemplate(
        tampon,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=24 * mm,
        bottomMargin=20 * mm,
        title=f"Rapport qualité run {run.id} — DataFlow ETL",
        author="DataFlow ETL",
        subject="Rapport qualité et lignée des données",
    )
    cadre = Frame(
        document.leftMargin,
        document.bottomMargin,
        document.width,
        document.height,
        id="contenu",
    )
    document.addPageTemplates([PageTemplate(id="page", frames=[cadre], onPage=_entete)])
    document.build(histoire, canvasmaker=_CanvasNumerote)
    return tampon.getvalue()
