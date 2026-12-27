"""Tests d'authentification, de rôles, d'en-têtes de sécurité et de comptes CLI.

Les tests HTTP demandent une base PostgreSQL migrée (0006, table app_users).
Ils sont ignorés si la base n'est pas joignable.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from app.api.deps import get_db
from app.cli import main
from app.db.session import build_engine
from app.main import create_app
from app.models import AppUser
from app.security import (
    AuthError,
    authentifier,
    creer_utilisateur,
    hash_password,
    verify_password,
)
from fastapi.testclient import TestClient
from sqlalchemy import delete, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from conftest import (
    charger_settings,
    creer_utilisateur_test,
    entetes_basiques,
    supprimer_utilisateur_test,
)

pytestmark = pytest.mark.integration


def test_hachage_scrypt_et_verification() -> None:
    empreinte = hash_password("motdepasse-solide")
    assert empreinte.startswith("scrypt$")
    assert "motdepasse-solide" not in empreinte
    assert verify_password("motdepasse-solide", empreinte) is True
    assert verify_password("mauvais-mot-de-passe", empreinte) is False
    autre = hash_password("motdepasse-solide")
    assert autre != empreinte
    assert verify_password("motdepasse-solide", autre) is True
    assert verify_password("x", "format-invalide") is False


def test_politique_mot_de_passe_et_role() -> None:
    with pytest.raises(ValueError, match="8 caractères"):
        hash_password("court")
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0006) non disponible")
    session = Session(moteur, expire_on_commit=False)
    try:
        with pytest.raises(AuthError, match="Rôle inconnu"):
            creer_utilisateur(session, f"u-{uuid.uuid4().hex[:6]}", "motdepasse-test", role="root")
        with pytest.raises(AuthError, match="8 caractères"):
            creer_utilisateur(session, f"u-{uuid.uuid4().hex[:6]}", "court", role="reader")
        nom = f"u-{uuid.uuid4().hex[:8]}"
        compte = creer_utilisateur(session, nom, "motdepasse-test", role="reader")
        assert compte.role == "reader" and compte.is_active is True
        with pytest.raises(AuthError, match="déjà existant"):
            creer_utilisateur(session, nom, "motdepasse-test", role="reader")
        assert authentifier(session, nom, "motdepasse-test") is not None
        assert authentifier(session, nom, "mauvais") is None
        session.execute(delete(AppUser).where(AppUser.id == compte.id))
        session.commit()
    finally:
        session.close()
        moteur.dispose()


@pytest.fixture
def session_db() -> Iterator[Session]:
    moteur = build_engine()
    try:
        with moteur.connect() as connexion:
            connexion.execute(text("SELECT username FROM app_users LIMIT 1"))
    except SQLAlchemyError:
        moteur.dispose()
        pytest.skip("PostgreSQL migré (0006) non disponible pour les tests d'intégration")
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
    try:
        with TestClient(application) as client_test:
            yield client_test
    finally:
        application.dependency_overrides.clear()


@pytest.fixture
def comptes(session_db: Session) -> Iterator[dict[str, dict[str, Any]]]:
    """Crée un compte par rôle, plus un compte désactivé."""
    lecture = creer_utilisateur_test(session_db, role="reader")
    exploitation = creer_utilisateur_test(session_db, role="operator")
    admin = creer_utilisateur_test(session_db, role="admin")
    inactif = creer_utilisateur_test(session_db, role="reader")
    compte_inactif = session_db.query(AppUser).filter_by(username=inactif[0]).one()
    compte_inactif.is_active = False
    session_db.commit()
    donnees: dict[str, dict[str, Any]] = {
        "lecture": {
            "username": lecture[0],
            "password": lecture[1],
            "headers": entetes_basiques(*lecture),
        },
        "exploitation": {
            "username": exploitation[0],
            "password": exploitation[1],
            "headers": entetes_basiques(*exploitation),
        },
        "admin": {
            "username": admin[0],
            "password": admin[1],
            "headers": entetes_basiques(*admin),
        },
        "inactif": {
            "username": inactif[0],
            "password": inactif[1],
            "headers": entetes_basiques(*inactif),
        },
    }
    try:
        yield donnees
    finally:
        for compte in donnees.values():
            supprimer_utilisateur_test(session_db, str(compte["username"]))


def test_endpoints_publics_et_protection_sans_identifiants(client: TestClient) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/health").status_code == 200

    for chemin in (
        "/ui",
        "/ui/runs",
        "/ui/impact",
        "/api/v1/runs",
        "/api/v1/auth/me",
    ):
        reponse = client.get(chemin)
        assert reponse.status_code == 401, chemin
        assert reponse.headers["www-authenticate"].startswith("Basic")
    assert client.post("/api/v1/runs/1/resume").status_code == 401


def test_mauvais_mot_de_passe_et_compte_desactive(
    client: TestClient, comptes: dict[str, dict[str, Any]]
) -> None:
    lecture = comptes["lecture"]
    mauvais = entetes_basiques(str(lecture["username"]), "mauvais-mot-de-passe")
    assert client.get("/api/v1/runs", headers=mauvais).status_code == 401

    inactif = comptes["inactif"]
    reponse = client.get("/api/v1/runs", headers=inactif["headers"])
    assert reponse.status_code == 401
    assert "désactivé" in reponse.json()["detail"]


def test_role_lecture_autorise_la_consultation_mais_pas_l_administration(
    client: TestClient, comptes: dict[str, dict[str, Any]]
) -> None:
    entetes = comptes["lecture"]["headers"]
    assert client.get("/api/v1/runs", headers=entetes).status_code == 200
    assert client.get("/api/v1/auth/me", headers=entetes).json()["role"] == "reader"
    assert client.get("/ui", headers=entetes).status_code == 200
    assert client.get("/ui/sources", headers=entetes).status_code == 200
    assert client.get("/ui/pipeline", headers=entetes).status_code == 200
    assert client.get("/ui/runs", headers=entetes).status_code == 200
    assert client.get("/ui/impact", headers=entetes).status_code == 200
    assert client.get("/ui/sales/INCONNU%3ATXN/lineage", headers=entetes).status_code == 404

    assert client.get("/api/v1/auth/users", headers=entetes).status_code == 403
    refus = client.post("/api/v1/runs/999999999/resume", headers=entetes)
    assert refus.status_code == 403
    assert "exploitation" in refus.json()["detail"]
    refus_lancement = client.post("/api/v1/runs", headers=entetes)
    assert refus_lancement.status_code == 403
    assert "exploitation" in refus_lancement.json()["detail"]


def test_role_exploitation_lance_et_reprend_mais_ne_gere_pas_les_comptes(
    client: TestClient, comptes: dict[str, dict[str, Any]]
) -> None:
    entetes = comptes["exploitation"]["headers"]
    assert client.get("/api/v1/auth/me", headers=entetes).json()["role"] == "operator"
    assert client.get("/api/v1/runs", headers=entetes).status_code == 200
    assert client.get("/ui/runs", headers=entetes).status_code == 200
    assert client.get("/ui/impact", headers=entetes).status_code == 200
    # Le contrôle de rôle passe : le run inconnu renvoie 404, pas 403.
    assert client.post("/api/v1/runs/999999999/resume", headers=entetes).status_code == 404
    assert client.get("/api/v1/auth/users", headers=entetes).status_code == 403


def test_lancement_operator_fichier_absent_renvoie_400(
    session_db: Session,
    tmp_path: Path,
    comptes: dict[str, dict[str, Any]],
) -> None:
    application = create_app(
        charger_settings(
            environment="ci",
            scheduler_input_file=tmp_path / "absent.csv",
        )
    )

    def _session_test() -> Iterator[Session]:
        yield session_db

    application.dependency_overrides[get_db] = _session_test
    try:
        with TestClient(application) as client:
            reponse = client.post("/api/v1/runs", headers=comptes["exploitation"]["headers"])
    finally:
        application.dependency_overrides.clear()
    assert reponse.status_code == 400
    assert "introuvable" in reponse.json()["detail"].lower()


def test_role_admin_autorise_l_administration(
    client: TestClient, comptes: dict[str, dict[str, Any]]
) -> None:
    entetes = comptes["admin"]["headers"]
    moi = client.get("/api/v1/auth/me", headers=entetes)
    assert moi.status_code == 200
    assert moi.json() == {"username": comptes["admin"]["username"], "role": "admin"}

    utilisateurs = client.get("/api/v1/auth/users", headers=entetes)
    assert utilisateurs.status_code == 200
    noms = {compte["username"]: compte["role"] for compte in utilisateurs.json()}
    assert noms[comptes["admin"]["username"]] == "admin"
    assert noms[comptes["lecture"]["username"]] == "reader"
    assert noms[comptes["exploitation"]["username"]] == "operator"
    assert all("password" not in champ for compte in utilisateurs.json() for champ in compte)

    # L'admin passe le contrôle de rôle : le run inconnu renvoie 404, pas 403.
    assert client.post("/api/v1/runs/999999999/resume", headers=entetes).status_code == 404
    assert client.get("/api/v1/runs/999999999", headers=entetes).status_code == 404


def test_en_tetes_de_securite_sur_succes_et_erreur(client: TestClient) -> None:
    for reponse in (client.get("/health"), client.get("/api/v1/runs")):
        assert reponse.headers["x-content-type-options"] == "nosniff"
        assert reponse.headers["x-frame-options"] == "DENY"
        assert reponse.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "geolocation=()" in reponse.headers["permissions-policy"]
        assert reponse.headers["cross-origin-opener-policy"] == "same-origin"
        assert "default-src 'self'" in reponse.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in reponse.headers["content-security-policy"]
        assert reponse.headers["x-correlation-id"]

    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "cdn.jsdelivr.net" in docs.headers["content-security-policy"]

    app_production = create_app(charger_settings(environment="production"))
    with TestClient(app_production) as client_prod:
        hsts = client_prod.get("/health")
    assert "max-age=" in hsts.headers["strict-transport-security"]


def test_cli_user_cree_liste_et_desactive_un_compte(
    session_db: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    nom = f"cli-{uuid.uuid4().hex[:8]}"
    try:
        code = main(
            [
                "--log-level",
                "ERROR",
                "user",
                "create",
                nom,
                "--role",
                "admin",
                "--password",
                "motdepasse-test",
            ]
        )
        assert code == 0
        assert nom in capsys.readouterr().out

        code_liste = main(["--log-level", "ERROR", "user", "list"])
        assert code_liste == 0
        assert nom in capsys.readouterr().out

        code_disable = main(["--log-level", "ERROR", "user", "disable", nom])
        assert code_disable == 0
        capsys.readouterr()
        compte = session_db.query(AppUser).filter_by(username=nom).one()
        assert compte.is_active is False

        code_mdp = main(
            [
                "--log-level",
                "ERROR",
                "user",
                "set-password",
                nom,
                "--password",
                "nouveau-mot-de-passe",
            ]
        )
        assert code_mdp == 0
        capsys.readouterr()
        session_db.expire_all()
        compte = session_db.query(AppUser).filter_by(username=nom).one()
        assert verify_password("nouveau-mot-de-passe", compte.password_hash)

        code_doublon = main(
            ["--log-level", "ERROR", "user", "create", nom, "--password", "motdepasse-test"]
        )
        assert code_doublon == 1
        assert "déjà existant" in capsys.readouterr().err
    finally:
        supprimer_utilisateur_test(session_db, nom)
