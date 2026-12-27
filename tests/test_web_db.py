"""Tests d'intégration des écrans HTML (MVP) et de l'export du rapport qualité.

Ces tests demandent une base PostgreSQL migrée (0005). Ils sont ignorés si la
base n'est pas joignable.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from app.api.deps import get_db
from app.db.session import build_engine
from app.extractors import import_file
from app.loaders import charger_run
from app.main import create_app
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    RejectedRecord,
    Sale,
)
from app.runs.impact import impact_fichier, impact_regle
from app.transform.pipeline import transformer_run
from app.ui.theme import echapper
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from conftest import (
    charger_settings,
    creer_utilisateur_test,
    entetes_basiques,
    supprimer_utilisateur_test,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT correlation_id, run_logs FROM pipeline_runs LIMIT 1"))
            connexion.execute(text("SELECT staged_record_id FROM sales LIMIT 1"))
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0005) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


@pytest.fixture
def client(session_db: Session) -> Iterator[TestClient]:
    application = create_app(charger_settings(environment="ci"))

    def _session_test() -> Iterator[Session]:
        yield session_db

    application.dependency_overrides[get_db] = _session_test
    username, mot_de_passe = creer_utilisateur_test(session_db, role="admin")
    try:
        with TestClient(
            application, headers=entetes_basiques(username, mot_de_passe)
        ) as client_test:
            yield client_test
    finally:
        application.dependency_overrides.clear()
        supprimer_utilisateur_test(session_db, username)


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


@pytest.fixture
def jeu_run(session_db: Session, tmp_path: Path) -> Iterator[dict[str, Any]]:
    """Crée un run complet : 2 lignes valides, 1 rejetée Q4, chargement effectué."""
    marque = uuid.uuid4().hex[:8]
    annee = str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)
    cle_client = "CUS-0040"
    cle_produit = "PRD-12"
    session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session_db.execute(delete(Product).where(Product.product_key == cle_produit))
    session_db.commit()

    source = DataSource(
        name=f"SRC-UI-{marque}",
        source_type="file",
        description="Source <test> UI",
    )
    session_db.add(source)
    session_db.flush()
    pipeline = Pipeline(
        name=f"pipeline-ui-{marque}",
        data_source_id=source.id,
        description="Pipeline de test UI",
    )
    session_db.add(pipeline)
    session_db.flush()
    run = PipelineRun(
        pipeline_id=pipeline.id,
        status="pending",
        correlation_id=f"corr-{marque}",
    )
    session_db.add(run)
    session_db.commit()

    lignes = [
        f"TXN-{annee}-000001,SRC-POS-01,2026-03-04,2,12.50,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000002,SRC-POS-01,2026-03-05,1,20.00,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
        f"TXN-{annee}-000003,SRC-POS-01,2026-03-06,0,10.00,EUR,{cle_client},{cle_produit},"
        "Awa Diallo,Sénégal,Sac en coton bio,Accessoires",
    ]
    fichier = tmp_path / f"ui_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    rapport_import = import_file(fichier, session_db, run_id=run.id)
    transformer_run(session_db, run.id)
    charger_run(session_db, run.id)
    rejet = session_db.scalar(
        select(RejectedRecord).where(RejectedRecord.run_id == run.id).order_by(RejectedRecord.id)
    )
    donnees: dict[str, Any] = {
        "run_id": run.id,
        "file_id": rapport_import.file_id,
        "raw_rejete_id": rejet.raw_record_id if rejet is not None else None,
        "fichier": fichier.name,
        "checksum": rapport_import.checksum_sha256,
        "business_key": f"SRC-POS-01:TXN-{annee}-000001",
        "cles": [
            f"SRC-POS-01:TXN-{annee}-000001",
            f"SRC-POS-01:TXN-{annee}-000002",
        ],
        "pipeline_nom": pipeline.name,
        "source_nom": source.name,
    }
    try:
        yield donnees
    finally:
        session_db.rollback()
        session_db.execute(delete(Sale).where(Sale.business_key.in_(list(donnees["cles"]))))
        session_db.execute(
            delete(ImportFile).where(ImportFile.checksum_sha256 == donnees["checksum"])
        )
        session_db.execute(delete(PipelineRun).where(PipelineRun.id == run.id))
        session_db.execute(delete(Pipeline).where(Pipeline.name == pipeline.name))
        session_db.execute(delete(DataSource).where(DataSource.name == source.name))
        session_db.execute(delete(Customer).where(Customer.customer_key == cle_client))
        session_db.execute(delete(Product).where(Product.product_key == cle_produit))
        session_db.commit()


def test_ecran_vue_ensemble(client: TestClient, jeu_run: dict[str, object]) -> None:
    reponse = client.get("/ui")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/html")
    corps = reponse.text
    assert "Vue d&#x27;ensemble" in corps
    assert "Sources" in corps and "Pipelines" in corps
    assert "Derniers runs" in corps
    assert f"#{jeu_run['run_id']}" in corps
    assert '<meta name="viewport"' in corps
    assert "/ui/sources" in corps and "/ui/pipeline" in corps and "/ui/runs" in corps


def test_ecran_sources(client: TestClient, jeu_run: dict[str, object]) -> None:
    reponse = client.get("/ui/sources")
    assert reponse.status_code == 200
    corps = reponse.text
    assert str(jeu_run["source_nom"]) in corps
    assert str(jeu_run["pipeline_nom"]) in corps
    assert "Source &lt;test&gt; UI" in corps
    assert "Source <test> UI" not in corps


def test_ecran_pipeline(client: TestClient, jeu_run: dict[str, object]) -> None:
    reponse = client.get("/ui/pipeline")
    assert reponse.status_code == 200
    corps = reponse.text
    assert str(jeu_run["pipeline_nom"]) in corps
    for code in ("Q1", "Q4", "Q10"):
        assert code in corps
    assert "Import" in corps and "Transformation" in corps and "Chargement" in corps


def test_ecran_historique_et_filtre(client: TestClient, jeu_run: dict[str, object]) -> None:
    reponse = client.get("/ui/runs")
    assert reponse.status_code == 200
    assert f"#{jeu_run['run_id']}" in reponse.text
    assert str(jeu_run["pipeline_nom"]) in reponse.text

    filtre = client.get("/ui/runs", params={"status": "success"})
    assert filtre.status_code == 200
    assert f"#{jeu_run['run_id']}" in filtre.text

    autre = client.get("/ui/runs", params={"status": "pending"})
    assert autre.status_code == 200
    assert f'<a href="/ui/runs/{jeu_run["run_id"]}">' not in autre.text


def test_ecran_detail_run(client: TestClient, jeu_run: dict[str, object]) -> None:
    run_id = jeu_run["run_id"]
    reponse = client.get(f"/ui/runs/{run_id}")
    assert reponse.status_code == 200
    corps = reponse.text
    assert f"Run #{run_id}" in corps
    assert str(jeu_run["pipeline_nom"]) in corps
    assert "Taux de rejet global" in corps
    assert "Q4" in corps
    assert "Rejets par champ" in corps
    assert f"/api/v1/runs/{run_id}/report.html" in corps
    assert f"/api/v1/runs/{run_id}/errors.csv" in corps
    assert "Logs du run" in corps


def test_ecran_detail_run_404_html(client: TestClient) -> None:
    reponse = client.get("/ui/runs/999999999")
    assert reponse.status_code == 404
    assert reponse.headers["content-type"].startswith("text/html")
    assert "Run introuvable" in reponse.text


def test_export_rapport_qualite_html_avec_indicateurs_et_lignee(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    run_id = jeu_run["run_id"]
    reponse = client.get(f"/api/v1/runs/{run_id}/report.html")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("text/html")
    assert "attachment" in reponse.headers["content-disposition"]
    assert f"rapport_qualite_run_{run_id}.html" in reponse.headers["content-disposition"]
    corps = reponse.text
    assert "Rapport qualité" in corps
    assert "Indicateurs qualité" in corps
    assert "Q4" in corps
    assert "Lignée simple des ventes chargées" in corps
    assert str(jeu_run["business_key"]) in corps
    assert str(jeu_run["fichier"]) in corps
    assert str(jeu_run["checksum"])[:12] in corps
    assert str(jeu_run["pipeline_nom"]) in corps
    assert "<!DOCTYPE html>" in corps


def test_export_rapport_qualite_404(client: TestClient) -> None:
    assert client.get("/api/v1/runs/999999999/report.html").status_code == 404
    assert client.get("/api/v1/runs/999999999/report.pdf").status_code == 404


def test_parcours_visuel_vente_depuis_le_detail_du_run(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    run_id = jeu_run["run_id"]
    detail = client.get(f"/ui/runs/{run_id}")
    assert detail.status_code == 200
    assert "Lignée visuelle" in detail.text
    lien = f"/ui/sales/{quote(str(jeu_run['business_key']), safe='')}/lineage"
    assert lien.replace("&", "&amp;") in detail.text

    reponse = client.get(lien)
    assert reponse.status_code == 200
    corps = reponse.text
    for attendu in (
        "Parcours d&#x27;une donnée",
        "Fichier source",
        "Enregistrement brut",
        "Ligne validée",
        "Table métier — vente",
        "Versions SCD2",
        "parcours-fleche",
        "↓",
        "SCD2",
        str(jeu_run["fichier"]),
        str(jeu_run["pipeline_nom"]),
        f'Run :</strong> <a href="/ui/runs/{run_id}">#{run_id}</a>',
        "courante",
    ):
        assert attendu in corps, attendu


def test_parcours_visuel_ligne_rejetee(client: TestClient, jeu_run: dict[str, object]) -> None:
    raw_id = jeu_run["raw_rejete_id"]
    assert raw_id is not None
    reponse = client.get(f"/ui/raw/{raw_id}/lineage")
    assert reponse.status_code == 200
    corps = reponse.text
    assert "Ligne rejetée" in corps
    assert "Q4" in corps
    assert "quantity" in corps
    assert "strictement positive" in corps
    assert "Aucune vente n'est issue de cette donnée" in corps


def test_parcours_et_impact_cas_introuvable(client: TestClient) -> None:
    introuvable = client.get("/ui/sales/INCONNU%3ATXN/lineage")
    assert introuvable.status_code == 404
    assert "n&#x27;existe pas" in introuvable.text
    assert client.get("/ui/raw/999999999/lineage").status_code == 404

    fichier = client.get("/ui/impact", params={"file_id": 999999999})
    assert fichier.status_code == 404
    assert "Aucune donnée" in fichier.text
    assert client.get("/ui/impact", params={"rule": "Q99"}).status_code == 404
    assert client.get("/ui/impact", params={"contract": "inconnu"}).status_code == 404


def test_vue_impact_fichier_regle_et_contrat(
    client: TestClient, session_db: Session, jeu_run: dict[str, object]
) -> None:
    file_id = int(str(jeu_run["file_id"]))
    calcul = impact_fichier(session_db, file_id)
    assert calcul is not None
    assert calcul.nb_bruts == 3
    assert calcul.nb_valides == 2
    assert calcul.nb_ventes == 2
    assert dict(calcul.rejets_par_regle)["Q4"] == 1

    impact = impact_regle(session_db, "Q4")
    assert impact is not None
    assert impact.nb_rejets >= 1
    assert all(rejet.rule_code == "Q4" for rejet in impact.rejets)

    page = client.get("/ui/impact", params={"file_id": file_id})
    assert page.status_code == 200
    corps = page.text
    assert f"Impact du fichier — {jeu_run['fichier']}" in corps
    assert f"#{jeu_run['run_id']}" in corps
    assert str(jeu_run["business_key"]) in corps
    assert "Q4" in corps
    assert "Si je rejoue ce fichier" in corps
    assert f"/ui/sales/{quote(str(jeu_run['business_key']), safe='')}/lineage" in corps

    page_regle = client.get("/ui/impact", params={"rule": "Q4"})
    assert page_regle.status_code == 200
    corps_regle = page_regle.text
    assert "Impact de la règle Q4" in corps_regle
    assert "Fichiers touchés" in corps_regle
    assert "Exemples de lignes rejetées" in corps_regle
    assert "quantity" in corps_regle
    assert "Si je corrige cette règle" in corps_regle

    page_contrat = client.get("/ui/impact", params={"contract": "ventes"})
    assert page_contrat.status_code == 200
    corps_contrat = page_contrat.text
    assert "Impact du contrat ventes" in corps_contrat
    assert "Écarts de dérive observés" in corps_contrat
    assert "Règles qualité liées au contrat" in corps_contrat
    assert "borne_invalide" in corps_contrat
    assert "quantité" in corps_contrat.lower() or "quantity" in corps_contrat


def test_vue_impact_accueil_liste_fichiers_regles_et_contrats(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    reponse = client.get("/ui/impact")
    assert reponse.status_code == 200
    corps = reponse.text
    assert "Par fichier importé" in corps
    assert "Par règle qualité" in corps
    assert "Par contrat de données" in corps
    assert str(jeu_run["fichier"]) in corps
    assert "Q1" in corps and "Q10" in corps
    assert "ventes" in corps and "clients" in corps and "produits" in corps


def test_export_rapport_qualite_pdf_lisible_et_complet(
    client: TestClient, jeu_run: dict[str, object]
) -> None:
    run_id = jeu_run["run_id"]
    reponse = client.get(f"/api/v1/runs/{run_id}/report.pdf")
    assert reponse.status_code == 200
    assert reponse.headers["content-type"].startswith("application/pdf")
    assert f"rapport_qualite_run_{run_id}.pdf" in reponse.headers["content-disposition"]
    assert reponse.content.startswith(b"%PDF")

    lecteur = PdfReader(BytesIO(reponse.content))
    assert len(lecteur.pages) >= 2
    texte = "\n".join(page.extract_text() or "" for page in lecteur.pages)
    for attendu in (
        "Rapport qualité du run",
        "Résumé en langage simple",
        "Les chiffres clés, expliqués",
        "Lignes rejetées",
        "Taux de rejet",
        "Glossaire des termes employés",
        "Ligne brute",
        "SCD2",
        "Rejets détaillés par règle",
        "Exemples de lignes fautives",
        "Q4",
        "lignée simple",
        "Conclusion et actions concrètes",
        f"Run #{run_id}",
        "Page 1 /",
    ):
        assert attendu in texte, attendu


def test_echappement_html() -> None:
    assert (
        echapper("<script>alert('x')</script>")
        == "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;"
    )
    assert echapper(None) == ""
