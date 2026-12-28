"""Tests d'intégration de l'export StockMind-AI (V2, semaine 4)."""

from __future__ import annotations

import csv
import hashlib
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from app.cli import main
from app.db.session import build_engine
from app.exports import ExportError, exporter_stockmind
from app.extractors import import_file
from app.loaders import charger_run
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    Sale,
)
from app.transform.pipeline import transformer_run
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT 1 FROM sale_versions LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0009) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


SOURCES_PARTAGEES = ("SRC-POS-01", "SRC-WEB-03")


def _sources_avant(session: Session) -> set[str]:
    return set(
        session.scalars(select(DataSource.name).where(DataSource.name.in_(SOURCES_PARTAGEES))).all()
    )


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def _creer_run_avec_ventes(
    session: Session, tmp_path: Path, marque: str
) -> tuple[PipelineRun, str, list[str], tuple[str, ...], tuple[str, ...], str, str]:
    """Crée un run réussi avec un client, deux produits et trois ventes."""
    annee = str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)
    # Q7/Q8 exigent des clés du référentiel : CUS-0001..0040 et PRD-01..12.
    cle_client = "CUS-0040"
    cle_produit_1 = "PRD-11"
    cle_produit_2 = "PRD-12"
    source_nom = f"SRC-EXP-{marque}"
    session.execute(delete(Customer).where(Customer.customer_key == cle_client))
    session.execute(delete(Product).where(Product.product_key.in_([cle_produit_1, cle_produit_2])))
    session.commit()
    pipeline_nom = f"pipeline-export-{marque}"
    lignes = [
        (
            f"TXN-{annee}-000001,SRC-POS-01,2026-04-01,2,12.50,EUR,"
            f"{cle_client},{cle_produit_1},Awa Export,Sénégal,Sac Export,Accessoires"
        ),
        (
            f"TXN-{annee}-000002,SRC-POS-01,2026-04-02,3,10.00,EUR,"
            f"{cle_client},{cle_produit_1},Awa Export,Sénégal,Sac Export,Accessoires"
        ),
        (
            f"TXN-{annee}-000003,SRC-WEB-03,2026-04-03,1,8.00,GBP,"
            f"{cle_client},{cle_produit_2},Awa Export,Sénégal,Casque Export,Électronique"
        ),
    ]
    fichier = tmp_path / f"export_{marque}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")

    source = DataSource(name=source_nom, source_type="file")
    session.add(source)
    session.flush()
    pipeline = Pipeline(name=pipeline_nom, data_source_id=source.id)
    session.add(pipeline)
    session.flush()
    run = PipelineRun(pipeline_id=pipeline.id, status="pending", trigger_origin="cli")
    session.add(run)
    session.commit()

    rapport_import = import_file(fichier, session, run_id=run.id)
    rapport_transformation = transformer_run(session, run.id)
    assert rapport_transformation.rows_valid == 3
    assert rapport_transformation.rows_rejected == 0
    rapport_chargement = charger_run(session, run.id)
    assert rapport_chargement.rows_inserted == 3
    assert rapport_chargement.sale_versions_created == 3
    assert rapport_chargement.errors == []
    cles_ventes = [
        f"SRC-POS-01:TXN-{annee}-000001",
        f"SRC-POS-01:TXN-{annee}-000002",
        f"SRC-WEB-03:TXN-{annee}-000003",
    ]
    return (
        run,
        rapport_import.checksum_sha256,
        cles_ventes,
        (cle_client,),
        (cle_produit_1, cle_produit_2),
        pipeline_nom,
        source_nom,
    )


def _lire_csv(chemin: Path) -> list[dict[str, str]]:
    with chemin.open(encoding="utf-8", newline="") as flux:
        return list(csv.DictReader(flux))


def _nettoyer(
    session: Session,
    *,
    run: PipelineRun | None,
    checksum: str | None,
    cles_ventes: list[str],
    clients: tuple[str, ...],
    produits: tuple[str, ...],
    pipeline_nom: str | None,
    sources: tuple[str, ...],
) -> None:
    session.rollback()
    if cles_ventes:
        session.execute(delete(Sale).where(Sale.business_key.in_(cles_ventes)))
        session.commit()
    if checksum is not None:
        session.execute(delete(ImportFile).where(ImportFile.checksum_sha256 == checksum))
        session.commit()
    if run is not None:
        session.execute(delete(PipelineRun).where(PipelineRun.id == run.id))
        session.commit()
    if pipeline_nom is not None:
        session.execute(delete(Pipeline).where(Pipeline.name == pipeline_nom))
        session.flush()
    if sources:
        session.execute(delete(DataSource).where(DataSource.name.in_(sources)))
    if clients:
        session.execute(delete(Customer).where(Customer.customer_key.in_(clients)))
    if produits:
        session.execute(delete(Product).where(Product.product_key.in_(produits)))
    session.commit()


def test_export_complet_manifeste_et_determinisme(session_db: Session, tmp_path: Path) -> None:
    marque = uuid.uuid4().hex[:8]
    sources_presentes = _sources_avant(session_db)
    run, checksum, cles_ventes, clients, produits, pipeline_nom, source_nom = (
        _creer_run_avec_ventes(session_db, tmp_path, marque)
    )
    try:
        avant = {
            "ventes": session_db.scalar(select(func.count(Sale.id))),
            "clients": session_db.scalar(select(func.count(Customer.id))),
            "produits": session_db.scalar(select(func.count(Product.id))),
        }
        rapport = exporter_stockmind(session_db, run.id, racine=tmp_path / "exports")
        assert rapport.run_id == run.id
        assert rapport.dossier.name == rapport.date_export
        assert rapport.dossier.parent == tmp_path / "exports"
        noms = [fichier.nom for fichier in rapport.fichiers]
        assert noms == [
            "produits.csv",
            "clients.csv",
            "ventes.csv",
            "synthese_produits.csv",
        ]
        assert rapport.total_lignes == sum(fichier.lignes for fichier in rapport.fichiers)
        assert rapport.total_lignes >= 8

        produits_csv = _lire_csv(rapport.dossier / "produits.csv")
        assert list(produits_csv[0]) == [
            "product_key",
            "name",
            "category",
            "default_unit_price",
        ]
        cles_produits_csv = [ligne["product_key"] for ligne in produits_csv]
        assert set(produits) <= set(cles_produits_csv)
        assert len(cles_produits_csv) == len(set(cles_produits_csv))  # une ligne par produit

        clients_csv = _lire_csv(rapport.dossier / "clients.csv")
        client_exporte = next(ligne for ligne in clients_csv if ligne["customer_key"] == clients[0])
        assert client_exporte == {
            "customer_key": clients[0],
            "name": "Awa Export",
            "country": "Sénégal",
        }
        cles_clients_csv = [ligne["customer_key"] for ligne in clients_csv]
        assert len(cles_clients_csv) == len(set(cles_clients_csv))

        ventes_csv = _lire_csv(rapport.dossier / "ventes.csv")
        nos_ventes = {
            ligne["business_key"]: ligne
            for ligne in ventes_csv
            if ligne["business_key"] in cles_ventes
        }
        assert set(nos_ventes) == set(cles_ventes)
        premiere = nos_ventes[cles_ventes[0]]
        assert premiere["amount"] == "25.00"
        assert premiere["currency"] == "EUR"
        assert premiere["sale_date"] == "2026-04-01"
        cles_ventes_csv = [ligne["business_key"] for ligne in ventes_csv]
        assert cles_ventes_csv == sorted(cles_ventes_csv)

        synthese = {
            ligne["product_key"]: ligne
            for ligne in _lire_csv(rapport.dossier / "synthese_produits.csv")
        }
        assert set(produits) <= set(synthese)
        for cle, nombre, quantite in session_db.execute(
            select(Sale.product_key, func.count(Sale.id), func.sum(Sale.quantity))
            .where(Sale.product_key.in_(produits))
            .group_by(Sale.product_key)
        ):
            assert synthese[cle]["sales_count"] == str(nombre)
            assert synthese[cle]["total_quantity"] == str(quantite)
        assert "EUR=" in synthese[produits[0]]["amounts_by_currency"]
        assert "GBP=" in synthese[produits[1]]["amounts_by_currency"]

        for chemin in rapport.dossier.iterdir():
            assert not chemin.name.startswith(".")
            assert not chemin.read_bytes().startswith(b"\xef\xbb\xbf")

        manifeste = json.loads(rapport.manifeste.read_text(encoding="utf-8"))
        assert manifeste["format"] == "dataflow-stockmind"
        assert manifeste["format_version"] == 1
        assert manifeste["run_id"] == run.id
        assert manifeste["encoding"] == "utf-8"
        assert manifeste["delimiter"] == ","
        decrits = {entree["nom"]: entree for entree in manifeste["fichiers"]}
        assert set(decrits) == set(noms)
        for nom, entree in decrits.items():
            contenu = (rapport.dossier / nom).read_bytes()
            assert entree["sha256"] == hashlib.sha256(contenu).hexdigest()
            assert int(entree["lignes"]) == len(_lire_csv(rapport.dossier / nom))
        assert manifeste["total_lignes"] == sum(
            int(entree["lignes"]) for entree in decrits.values()
        )

        # Un second export du même run produit exactement les mêmes octets.
        premier_manifeste = rapport.manifeste.read_bytes()
        empreintes = {
            fichier.nom: (rapport.dossier / fichier.nom).read_bytes()
            for fichier in rapport.fichiers
        }
        rapport2 = exporter_stockmind(session_db, run.id, racine=tmp_path / "exports")
        assert rapport2.dossier == rapport.dossier
        assert rapport2.manifeste.read_bytes() == premier_manifeste
        for nom, contenu in empreintes.items():
            assert (rapport2.dossier / nom).read_bytes() == contenu

        apres = {
            "ventes": session_db.scalar(select(func.count(Sale.id))),
            "clients": session_db.scalar(select(func.count(Customer.id))),
            "produits": session_db.scalar(select(func.count(Product.id))),
        }
        assert apres == avant
    finally:
        _nettoyer(
            session_db,
            run=run,
            checksum=checksum,
            cles_ventes=cles_ventes,
            clients=clients,
            produits=produits,
            pipeline_nom=pipeline_nom,
            sources=(
                source_nom,
                *[nom for nom in SOURCES_PARTAGEES if nom not in sources_presentes],
            ),
        )


def test_fichier_inchange_ne_change_pas_les_donnees_exportees(
    session_db: Session, tmp_path: Path
) -> None:
    marque = uuid.uuid4().hex[:8]
    sources_presentes = _sources_avant(session_db)
    run1, checksum, cles_ventes, clients, produits, pipeline_nom, source_nom = (
        _creer_run_avec_ventes(session_db, tmp_path, marque)
    )
    run2: PipelineRun | None = None
    try:
        premier = exporter_stockmind(session_db, run1.id, racine=tmp_path / "exports")
        empreintes = {
            fichier.nom: (premier.dossier / fichier.nom).read_bytes()
            for fichier in premier.fichiers
        }

        run2 = PipelineRun(pipeline_id=run1.pipeline_id, status="pending", trigger_origin="cli")
        session_db.add(run2)
        session_db.commit()
        fichier = tmp_path / f"export_{marque}.csv"
        rapport_import = import_file(fichier, session_db, run_id=run2.id)
        assert rapport_import.status == "duplicate"
        rapport_transformation = transformer_run(session_db, run2.id)
        assert rapport_transformation.rows_read == 0
        rapport_chargement = charger_run(session_db, run2.id)
        assert rapport_chargement.rows_loaded == 0
        assert rapport_chargement.rows_inserted == 0
        assert rapport_chargement.sale_versions_created == 0

        second = exporter_stockmind(session_db, run2.id, racine=tmp_path / "exports")
        for nom, contenu in empreintes.items():
            assert (second.dossier / nom).read_bytes() == contenu
        manifeste_1 = json.loads(premier.manifeste.read_text(encoding="utf-8"))
        manifeste_2 = json.loads(second.manifeste.read_text(encoding="utf-8"))
        assert manifeste_1["fichiers"] == manifeste_2["fichiers"]
        assert manifeste_1["total_lignes"] == manifeste_2["total_lignes"]
    finally:
        if run2 is not None:
            session_db.execute(delete(PipelineRun).where(PipelineRun.id == run2.id))
            session_db.commit()
        _nettoyer(
            session_db,
            run=run1,
            checksum=checksum,
            cles_ventes=cles_ventes,
            clients=clients,
            produits=produits,
            pipeline_nom=pipeline_nom,
            sources=(
                source_nom,
                *[nom for nom in SOURCES_PARTAGEES if nom not in sources_presentes],
            ),
        )


def test_export_refuse_un_run_rate_ou_introuvable(session_db: Session, tmp_path: Path) -> None:
    marque = uuid.uuid4().hex[:8]
    source = DataSource(name=f"SRC-ECHEC-EXP-{marque}", source_type="file")
    session_db.add(source)
    session_db.flush()
    pipeline = Pipeline(name=f"pipeline-echec-export-{marque}", data_source_id=source.id)
    session_db.add(pipeline)
    session_db.flush()
    run = PipelineRun(
        pipeline_id=pipeline.id,
        status="failed",
        finished_at=datetime.now(UTC),
        error_message="fichier illisible",
    )
    session_db.add(run)
    session_db.commit()
    try:
        racine = tmp_path / "exports"
        with pytest.raises(ExportError, match="pas réussi"):
            exporter_stockmind(session_db, run.id, racine=racine)
        assert not racine.exists()
        with pytest.raises(ExportError, match="introuvable"):
            exporter_stockmind(session_db, 999_999_999, racine=racine)
        assert not racine.exists()
    finally:
        _nettoyer(
            session_db,
            run=run,
            checksum=None,
            cles_ventes=[],
            clients=(),
            produits=(),
            pipeline_nom=pipeline.name,
            sources=(source.name,),
        )


def test_cli_export_stockmind_et_message_sur_run_rate(
    session_db: Session, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    marque = uuid.uuid4().hex[:8]
    sources_presentes = _sources_avant(session_db)
    run, checksum, cles_ventes, clients, produits, pipeline_nom, source_nom = (
        _creer_run_avec_ventes(session_db, tmp_path, marque)
    )
    try:
        racine = tmp_path / "cli-exports"
        code = main(
            [
                "--log-level",
                "ERROR",
                "export-stockmind",
                str(run.id),
                "--output-dir",
                str(racine),
            ]
        )
        assert code == 0
        sortie: dict[str, Any] = json.loads(capsys.readouterr().out)
        assert sortie["run_id"] == run.id
        assert Path(sortie["manifeste"]).is_file()
        assert {fichier["nom"] for fichier in sortie["fichiers"]} == {
            "produits.csv",
            "clients.csv",
            "ventes.csv",
            "synthese_produits.csv",
        }
        assert sortie["total_lignes"] == sum(
            int(fichier["lignes"]) for fichier in sortie["fichiers"]
        )

        code_rate = main(["--log-level", "ERROR", "export-stockmind", "999999999"])
        assert code_rate == 1
        capture = capsys.readouterr()
        assert capture.out == ""
        assert "introuvable" in capture.err
    finally:
        _nettoyer(
            session_db,
            run=run,
            checksum=checksum,
            cles_ventes=cles_ventes,
            clients=clients,
            produits=produits,
            pipeline_nom=pipeline_nom,
            sources=(
                source_nom,
                *[nom for nom in SOURCES_PARTAGEES if nom not in sources_presentes],
            ),
        )
