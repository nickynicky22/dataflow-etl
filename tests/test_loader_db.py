"""Tests d'intégration du chargement idempotent et du SCD2 (semaine 3).

Ces tests demandent une base PostgreSQL migrée (migration 0004). Ils sont
ignorés si la base n'est pas joignable ou pas à jour.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from app.db.session import build_engine
from app.extractors import import_file
from app.loaders import charger_run
from app.models import (
    Customer,
    DataSource,
    ImportFile,
    Pipeline,
    PipelineRun,
    Product,
    RawRecord,
    Sale,
    SaleVersion,
    StagedRecord,
)
from app.transform.pipeline import transformer_run
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration

SOURCES_PARTAGEES = ("SRC-POS-01", "SRC-SHOP-02", "SRC-WEB-03")


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT load_report FROM pipeline_runs LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0004) non disponible pour les tests d'intégration")
    session = Session(moteur, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()
        moteur.dispose()


def _annee_unique() -> str:
    return str(int(uuid.uuid4().hex[:6], 16) % 9000 + 1000)


def _sources_avant(session: Session) -> set[str]:
    return set(
        session.scalars(select(DataSource.name).where(DataSource.name.in_(SOURCES_PARTAGEES))).all()
    )


def _entete_csv() -> str:
    return (
        "transaction_id,source_id,sale_date,quantity,unit_price,currency,"
        "customer_key,product_key,customer_name,customer_country,product_name,product_category\n"
    )


def _ligne(
    transaction_id: str,
    *,
    source_id: str = "SRC-POS-01",
    sale_date: str = "2026-03-04",
    quantity: str = "2",
    unit_price: str = "12.50",
    currency: str = "EUR",
    customer_key: str = "CUS-0037",
    product_key: str = "PRD-11",
    customer_name: str = "Client Test",
    customer_country: str = "France",
    product_name: str = "Produit Test",
    product_category: str = "Accessoires",
) -> str:
    return ",".join(
        [
            transaction_id,
            source_id,
            sale_date,
            quantity,
            unit_price,
            currency,
            customer_key,
            product_key,
            customer_name,
            customer_country,
            product_name,
            product_category,
        ]
    )


def _creer_run(session: Session, marque: str, *, force_reprocess: bool = False) -> PipelineRun:
    source = DataSource(name=f"SRC-LOAD-{marque}", source_type="file")
    session.add(source)
    session.flush()
    pipeline = Pipeline(name=f"pipeline-load-{marque}", data_source_id=source.id)
    session.add(pipeline)
    session.flush()
    run = PipelineRun(
        pipeline_id=pipeline.id,
        status="pending",
        force_reprocess=force_reprocess,
    )
    session.add(run)
    session.commit()
    return run


def _importer_transformer(
    session: Session,
    run: PipelineRun,
    tmp_path: Path,
    marque: str,
    lignes: list[str],
    suffixe: str = "",
) -> str:
    fichier = tmp_path / f"ventes_{marque}{suffixe}.csv"
    fichier.write_text(_entete_csv() + "\n".join(lignes) + "\n", encoding="utf-8")
    rapport_import = import_file(fichier, session, run_id=run.id)
    rapport_transformation = transformer_run(session, run.id)
    assert rapport_transformation.rows_valid == len(lignes)
    assert rapport_transformation.rows_rejected == 0
    return rapport_import.checksum_sha256


def _purger_cles(
    session: Session,
    cles_clients: tuple[str, ...],
    cles_produits: tuple[str, ...],
) -> None:
    if cles_clients:
        session.execute(delete(Customer).where(Customer.customer_key.in_(cles_clients)))
    if cles_produits:
        session.execute(delete(Product).where(Product.product_key.in_(cles_produits)))
    session.commit()


def _nettoyer(
    session: Session,
    *,
    marques: list[str],
    checksums: list[str],
    run_ids: list[int],
    business_keys: list[str],
    cles_clients: tuple[str, ...],
    cles_produits: tuple[str, ...],
    sources_initiales: set[str],
) -> None:
    if business_keys:
        session.execute(delete(Sale).where(Sale.business_key.in_(business_keys)))
        session.commit()
    if checksums:
        session.execute(delete(ImportFile).where(ImportFile.checksum_sha256.in_(checksums)))
        session.commit()
    if run_ids:
        session.execute(delete(PipelineRun).where(PipelineRun.id.in_(run_ids)))
        session.commit()
    if marques:
        noms_pipelines = [f"pipeline-load-{marque}" for marque in marques]
        noms_sources = [f"SRC-LOAD-{marque}" for marque in marques]
        session.execute(delete(Pipeline).where(Pipeline.name.in_(noms_pipelines)))
        session.flush()
        session.execute(delete(DataSource).where(DataSource.name.in_(noms_sources)))
    _purger_cles(session, cles_clients, cles_produits)
    for nom in SOURCES_PARTAGEES:
        if nom not in sources_initiales:
            session.execute(delete(DataSource).where(DataSource.name == nom))
    session.commit()


def _business_keys(annee: str, numeros: tuple[str, ...]) -> list[str]:
    return [f"SRC-POS-01:TXN-{annee}-{numero}" for numero in numeros]


def test_chargement_initial_puis_rejeu_identique_sans_doublon(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cles_clients = ("CUS-0037",)
    cles_produits = ("PRD-11",)
    sources_initiales = _sources_avant(session_db)
    _purger_cles(session_db, cles_clients, cles_produits)
    marques: list[str] = []
    checksums: list[str] = []
    run_ids: list[int] = []
    keys = _business_keys(annee, ("000001", "000002"))
    try:
        run = _creer_run(session_db, marque)
        marques.append(marque)
        run_ids.append(run.id)
        lignes = [
            _ligne(
                f"TXN-{annee}-000001",
                customer_name="Client Initial",
                product_name="Sac Test",
            ),
            _ligne(
                f"TXN-{annee}-000002",
                quantity="3",
                unit_price="10.00",
                customer_name="Client Initial",
                product_name="Sac Test",
            ),
        ]
        checksums.append(_importer_transformer(session_db, run, tmp_path, marque, lignes))

        rapport = charger_run(session_db, run.id)
        assert rapport.rows_loaded == 2
        assert rapport.rows_inserted == 2
        assert rapport.rows_updated == 0
        assert rapport.rows_unchanged == 0
        assert rapport.customer_versions_created == 1
        assert rapport.product_versions_created == 1
        assert rapport.scd2_versions_created == 2
        assert rapport.batches_processed == 1
        assert rapport.errors == []

        ventes = session_db.scalars(select(Sale).where(Sale.business_key.in_(keys))).all()
        assert len(ventes) == 2
        par_cle = {vente.business_key: vente for vente in ventes}
        premiere = par_cle[keys[0]]
        assert premiere.amount == Decimal("25.00")
        assert premiere.row_checksum
        assert premiere.run_id == run.id
        assert premiere.source_id == "SRC-POS-01"

        clients = session_db.scalars(
            select(Customer).where(Customer.customer_key == "CUS-0037")
        ).all()
        assert len(clients) == 1
        client = clients[0]
        assert client.version == 1
        assert client.is_current is True
        assert client.valid_to is None
        assert client.name == "Client Initial"

        produits = session_db.scalars(select(Product).where(Product.product_key == "PRD-11")).all()
        assert len(produits) == 1
        produit = produits[0]
        assert produit.version == 1
        assert produit.is_current is True
        assert produit.valid_to is None
        assert produit.name == "Sac Test"

        session_db.expire_all()
        run_relu = session_db.get(PipelineRun, run.id)
        assert run_relu is not None
        assert run_relu.status == "success"
        assert run_relu.load_report is not None
        assert run_relu.load_report["rows_loaded"] == 2
        assert run_relu.load_report["rows_inserted"] == 2
        assert run_relu.load_report["rows_updated"] == 0
        assert run_relu.load_report["rows_unchanged"] == 0
        assert run_relu.load_report["scd2_versions_created"] == 2
        assert run_relu.load_report["errors"] == []

        # Rejeu identique du même run : aucun doublon, aucune perte.
        rapport2 = charger_run(session_db, run.id)
        assert rapport2.rows_loaded == 2
        assert rapport2.rows_inserted == 0
        assert rapport2.rows_updated == 0
        assert rapport2.rows_unchanged == 2
        assert rapport2.scd2_versions_created == 0
        assert rapport2.errors == []
        assert (
            session_db.scalar(select(func.count(Sale.id)).where(Sale.business_key.in_(keys))) == 2
        )
        assert (
            session_db.scalar(
                select(func.count(Customer.id)).where(Customer.customer_key == "CUS-0037")
            )
            == 1
        )
        assert (
            session_db.scalar(select(func.count(Product.id)).where(Product.product_key == "PRD-11"))
            == 1
        )
    finally:
        _nettoyer(
            session_db,
            marques=marques,
            checksums=checksums,
            run_ids=run_ids,
            business_keys=keys,
            cles_clients=cles_clients,
            cles_produits=cles_produits,
            sources_initiales=sources_initiales,
        )


def test_scd2_changement_attribut_puis_retour_valeur_anterieure(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cles_clients = ("CUS-0038",)
    cles_produits = ("PRD-12",)
    sources_initiales = _sources_avant(session_db)
    _purger_cles(session_db, cles_clients, cles_produits)
    marques: list[str] = []
    checksums: list[str] = []
    run_ids: list[int] = []
    keys = _business_keys(annee, ("000001",))
    transaction_id = f"TXN-{annee}-000001"
    try:
        # Run 1 : version initiale.
        run1 = _creer_run(session_db, f"{marque}-1")
        marques.append(f"{marque}-1")
        run_ids.append(run1.id)
        lignes1 = [
            _ligne(
                transaction_id,
                customer_key="CUS-0038",
                product_key="PRD-12",
                customer_name="Awa Diallo",
                customer_country="Sénégal",
                product_name="Sac en coton bio",
                product_category="Accessoires",
            )
        ]
        checksums.append(_importer_transformer(session_db, run1, tmp_path, f"{marque}-1", lignes1))
        rapport1 = charger_run(session_db, run1.id)
        assert rapport1.rows_inserted == 1
        assert rapport1.customer_versions_created == 1
        assert rapport1.product_versions_created == 1

        # Run 2 : changement de nom client et de catégorie produit.
        run2 = _creer_run(session_db, f"{marque}-2")
        marques.append(f"{marque}-2")
        run_ids.append(run2.id)
        lignes2 = [
            _ligne(
                transaction_id,
                customer_key="CUS-0038",
                product_key="PRD-12",
                customer_name="Awa Ndiaye",
                customer_country="Sénégal",
                product_name="Sac en coton bio",
                product_category="Maison",
            )
        ]
        checksums.append(_importer_transformer(session_db, run2, tmp_path, f"{marque}-2", lignes2))
        rapport2 = charger_run(session_db, run2.id)
        assert rapport2.rows_loaded == 1
        assert rapport2.rows_inserted == 0
        assert rapport2.rows_updated == 0
        assert rapport2.rows_unchanged == 1
        assert rapport2.customer_versions_created == 1
        assert rapport2.product_versions_created == 1

        session_db.expire_all()
        clients = session_db.scalars(
            select(Customer).where(Customer.customer_key == "CUS-0038").order_by(Customer.version)
        ).all()
        assert [client.version for client in clients] == [1, 2]
        assert [client.is_current for client in clients] == [False, True]
        ancien_client, nouveau_client = clients
        assert ancien_client.valid_to is not None
        assert isinstance(ancien_client.valid_to, datetime)
        assert ancien_client.valid_to > ancien_client.valid_from
        assert nouveau_client.valid_from >= ancien_client.valid_to
        assert nouveau_client.valid_to is None
        assert ancien_client.name == "Awa Diallo"
        assert nouveau_client.name == "Awa Ndiaye"
        assert (
            session_db.scalar(
                select(func.count(Customer.id)).where(
                    Customer.customer_key == "CUS-0038",
                    Customer.is_current.is_(True),
                )
            )
            == 1
        )

        produits = session_db.scalars(
            select(Product).where(Product.product_key == "PRD-12").order_by(Product.version)
        ).all()
        assert [produit.version for produit in produits] == [1, 2]
        assert [produit.is_current for produit in produits] == [False, True]
        assert produits[0].category == "Accessoires"
        assert produits[1].category == "Maison"
        assert produits[0].valid_to is not None
        assert produits[1].valid_to is None

        # Run 3 : retour aux valeurs antérieures -> nouvelle version, pas de réactivation.
        run3 = _creer_run(session_db, f"{marque}-3")
        marques.append(f"{marque}-3")
        run_ids.append(run3.id)
        # Fichier différent (espaces autour de la devise) mais ligne normalisée identique.
        lignes3 = [
            _ligne(
                transaction_id,
                currency=" EUR ",
                customer_key="CUS-0038",
                product_key="PRD-12",
                customer_name="Awa Diallo",
                customer_country="Sénégal",
                product_name="Sac en coton bio",
                product_category="Accessoires",
            )
        ]
        checksums.append(_importer_transformer(session_db, run3, tmp_path, f"{marque}-3", lignes3))
        rapport3 = charger_run(session_db, run3.id)
        assert rapport3.rows_inserted == 0
        assert rapport3.rows_updated == 0
        assert rapport3.rows_unchanged == 1
        assert rapport3.customer_versions_created == 1
        assert rapport3.product_versions_created == 1

        session_db.expire_all()
        clients = session_db.scalars(
            select(Customer).where(Customer.customer_key == "CUS-0038").order_by(Customer.version)
        ).all()
        assert [client.version for client in clients] == [1, 2, 3]
        assert [client.is_current for client in clients] == [False, False, True]
        assert clients[2].name == "Awa Diallo"
        assert clients[2].id != clients[0].id
        assert clients[2].valid_from > clients[1].valid_from
        assert clients[1].valid_to is not None
        assert clients[2].valid_from >= clients[1].valid_to
        assert (
            session_db.scalar(
                select(func.count(Customer.id)).where(
                    Customer.customer_key == "CUS-0038",
                    Customer.is_current.is_(True),
                )
            )
            == 1
        )

        produits = session_db.scalars(
            select(Product).where(Product.product_key == "PRD-12").order_by(Product.version)
        ).all()
        assert [produit.version for produit in produits] == [1, 2, 3]
        assert [produit.is_current for produit in produits] == [False, False, True]
        assert produits[2].category == "Accessoires"

        ventes = session_db.scalars(select(Sale).where(Sale.business_key.in_(keys))).all()
        assert len(ventes) == 1
        assert ventes[0].run_id == run1.id
    finally:
        _nettoyer(
            session_db,
            marques=marques,
            checksums=checksums,
            run_ids=run_ids,
            business_keys=keys,
            cles_clients=cles_clients,
            cles_produits=cles_produits,
            sources_initiales=sources_initiales,
        )


def test_plusieurs_runs_successifs_et_force_reprocess(tmp_path: Path, session_db: Session) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cles_clients = ("CUS-0039",)
    cles_produits = ("PRD-10",)
    sources_initiales = _sources_avant(session_db)
    _purger_cles(session_db, cles_clients, cles_produits)
    marques: list[str] = []
    checksums: list[str] = []
    run_ids: list[int] = []
    keys = _business_keys(annee, ("000001", "000002", "000003"))
    try:
        commun = {
            "customer_key": "CUS-0039",
            "product_key": "PRD-10",
            "customer_name": "Client Successif",
            "product_name": "Produit Successif",
        }
        run1 = _creer_run(session_db, f"{marque}-1")
        marques.append(f"{marque}-1")
        run_ids.append(run1.id)
        lignes1 = [
            _ligne(f"TXN-{annee}-000001", **commun),
            _ligne(f"TXN-{annee}-000002", quantity="2", **commun),
        ]
        checksums.append(_importer_transformer(session_db, run1, tmp_path, f"{marque}-1", lignes1))
        rapport1 = charger_run(session_db, run1.id)
        assert rapport1.rows_inserted == 2
        assert rapport1.rows_updated == 0
        assert rapport1.rows_unchanged == 0
        assert rapport1.sale_versions_created == 2

        # Run 2 : transaction 1 identique (même clé + même empreinte) et transaction 3 nouvelle.
        run2 = _creer_run(session_db, f"{marque}-2")
        marques.append(f"{marque}-2")
        run_ids.append(run2.id)
        lignes2 = [
            _ligne(f"TXN-{annee}-000001", **commun),
            _ligne(f"TXN-{annee}-000003", **commun),
        ]
        checksums.append(_importer_transformer(session_db, run2, tmp_path, f"{marque}-2", lignes2))
        rapport2 = charger_run(session_db, run2.id)
        assert rapport2.rows_loaded == 2
        assert rapport2.rows_inserted == 1
        assert rapport2.rows_updated == 0
        assert rapport2.rows_unchanged == 1
        assert rapport2.sale_versions_created == 1  # seule la nouvelle vente crée une version
        assert rapport2.scd2_versions_created == 0
        assert (
            session_db.scalar(select(func.count(Sale.id)).where(Sale.business_key.in_(keys))) == 3
        )

        # Run 3 : transaction 2 modifiée (quantité) -> mise à jour, pas de doublon.
        run3 = _creer_run(session_db, f"{marque}-3")
        marques.append(f"{marque}-3")
        run_ids.append(run3.id)
        lignes3 = [_ligne(f"TXN-{annee}-000002", quantity="5", **commun)]
        checksums.append(_importer_transformer(session_db, run3, tmp_path, f"{marque}-3", lignes3))
        rapport3 = charger_run(session_db, run3.id)
        assert rapport3.rows_loaded == 1
        assert rapport3.rows_inserted == 0
        assert rapport3.rows_updated == 1
        assert rapport3.rows_unchanged == 0
        assert rapport3.sale_versions_created == 1
        versions = session_db.scalars(
            select(SaleVersion)
            .where(SaleVersion.business_key == keys[1])
            .order_by(SaleVersion.version)
        ).all()
        assert [version.version for version in versions] == [1, 2]
        assert [version.is_current for version in versions] == [False, True]
        assert versions[0].quantity == 2
        assert versions[1].quantity == 5
        assert versions[0].valid_to is not None
        assert versions[1].valid_to is None
        assert versions[0].sale_id == versions[1].sale_id
        assert (
            session_db.scalar(select(func.count(Sale.id)).where(Sale.business_key.in_(keys))) == 3
        )
        vente2 = session_db.scalar(select(Sale).where(Sale.business_key == keys[1]))
        assert vente2 is not None
        assert vente2.quantity == 5
        assert vente2.amount == Decimal("62.50")

        # force_reprocess : même clé + même empreinte est rechargée et comptée mise à jour.
        run2.force_reprocess = True
        session_db.commit()
        rapport_force = charger_run(session_db, run2.id)
        assert rapport_force.force_reprocess is True
        assert rapport_force.rows_loaded == 2
        assert rapport_force.rows_inserted == 0
        assert rapport_force.rows_updated == 2
        assert rapport_force.rows_unchanged == 0
        assert rapport_force.sale_versions_created == 0
        assert rapport_force.scd2_versions_created == 0
        assert (
            session_db.scalar(
                select(func.count(SaleVersion.id)).where(SaleVersion.business_key.in_(keys[:2]))
            )
            == 3
        )
        assert (
            session_db.scalar(select(func.count(Sale.id)).where(Sale.business_key.in_(keys))) == 3
        )
    finally:
        _nettoyer(
            session_db,
            marques=marques,
            checksums=checksums,
            run_ids=run_ids,
            business_keys=keys,
            cles_clients=cles_clients,
            cles_produits=cles_produits,
            sources_initiales=sources_initiales,
        )


def test_rollback_du_lot_en_echec_sans_perte_des_lots_valides(
    tmp_path: Path, session_db: Session
) -> None:
    marque = uuid.uuid4().hex[:8]
    annee = _annee_unique()
    cles_clients = ("CUS-0036", "CUS-0035")
    cles_produits = ("PRD-09", "PRD-08")
    sources_initiales = _sources_avant(session_db)
    _purger_cles(session_db, cles_clients, cles_produits)
    marques: list[str] = []
    checksums: list[str] = []
    run_ids: list[int] = []
    keys = _business_keys(annee, ("000001", "000002", "000003", "000004"))
    try:
        run = _creer_run(session_db, marque)
        marques.append(marque)
        run_ids.append(run.id)
        commun = {
            "customer_key": "CUS-0036",
            "product_key": "PRD-09",
            "customer_name": "Client Rollback",
            "product_name": "Produit Rollback",
        }
        lignes = [
            _ligne(f"TXN-{annee}-000001", **commun),
            _ligne(f"TXN-{annee}-000002", **commun),
            _ligne(
                f"TXN-{annee}-000003",
                customer_key="CUS-0035",
                product_key="PRD-08",
                customer_name="Client Rollback",
                product_name="Produit Rollback",
            ),
        ]
        checksum = _importer_transformer(session_db, run, tmp_path, marque, lignes)
        checksums.append(checksum)

        # Ligne stagée invalide en base (quantity = 0 viole la contrainte ck_sales_quantity).
        fichier = session_db.scalar(
            select(ImportFile).where(ImportFile.checksum_sha256 == checksum)
        )
        assert fichier is not None
        payload_invalide: dict[str, Any] = {
            "transaction_id": f"TXN-{annee}-000004",
            "source_id": "SRC-POS-01",
            "sale_date": "2026-03-04",
            "quantity": 0,
            "unit_price": "10.00",
            "amount": "0.00",
            "currency": "EUR",
            "customer_key": "CUS-0036",
            "product_key": "PRD-09",
            "client": {
                "customer_key": "CUS-0036",
                "name": "Client Rollback",
                "country": "France",
                "hashed_email": None,
            },
            "product": {
                "product_key": "PRD-09",
                "name": "Produit Rollback",
                "category": "Accessoires",
                "default_unit_price": None,
            },
        }
        brut = RawRecord(
            file_id=fichier.id,
            row_number=99,
            row_checksum="0" * 64,
            payload=payload_invalide,
        )
        session_db.add(brut)
        session_db.flush()
        session_db.add(
            StagedRecord(
                raw_record_id=brut.id,
                file_id=fichier.id,
                run_id=run.id,
                row_number=99,
                entity_type="sale",
                payload=payload_invalide,
                quality_warnings=[],
                is_valid=True,
            )
        )
        session_db.commit()

        # Lot 1 : transactions 1 et 2 (valide, validé). Lot 2 : transaction 3 + ligne invalide
        # -> tout le lot 2 est annulé, y compris la transaction 3 valide et CUS-0035/PRD-08.
        rapport = charger_run(session_db, run.id, batch_size=2)
        assert rapport.rows_loaded == 2
        assert rapport.rows_inserted == 2
        assert rapport.rows_updated == 0
        assert rapport.rows_unchanged == 0
        assert rapport.batches_processed == 1
        assert len(rapport.errors) == 1
        assert "Échec du lot 2" in rapport.errors[0]

        cles_chargees = keys[:2]
        assert (
            session_db.scalar(
                select(func.count(Sale.id)).where(Sale.business_key.in_(cles_chargees))
            )
            == 2
        )
        assert (
            session_db.scalar(select(func.count(Sale.id)).where(Sale.business_key.in_(keys[2:])))
            == 0
        )
        assert (
            session_db.scalar(
                select(func.count(Customer.id)).where(Customer.customer_key == "CUS-0035")
            )
            == 0
        )
        assert (
            session_db.scalar(select(func.count(Product.id)).where(Product.product_key == "PRD-08"))
            == 0
        )

        session_db.expire_all()
        run_relu = session_db.get(PipelineRun, run.id)
        assert run_relu is not None
        assert run_relu.status == "failed"
        assert run_relu.error_message is not None
        assert "Échec du lot 2" in run_relu.error_message
        assert run_relu.load_report is not None
        assert run_relu.load_report["rows_inserted"] == 2
        assert run_relu.load_report["rows_loaded"] == 2
        assert len(run_relu.load_report["errors"]) == 1
    finally:
        _nettoyer(
            session_db,
            marques=marques,
            checksums=checksums,
            run_ids=run_ids,
            business_keys=keys,
            cles_clients=cles_clients,
            cles_produits=cles_produits,
            sources_initiales=sources_initiales,
        )
