"""Tests de la limitation de débit (fenêtre glissante et middleware HTTP)."""

from __future__ import annotations

from app.main import create_app
from app.security.rate_limit import LimiteurDebit
from fastapi.testclient import TestClient

from conftest import charger_settings


def test_fenetre_glissante_autorise_puis_refuse_avec_retry_after() -> None:
    limiteur = LimiteurDebit(max_requetes=2, fenetre_secondes=10)
    assert limiteur.autoriser("client-a", maintenant=0.0) == (True, 0)
    assert limiteur.autoriser("client-a", maintenant=1.0) == (True, 0)
    autorise, retry_after = limiteur.autoriser("client-a", maintenant=2.0)
    assert autorise is False
    assert retry_after == 8
    # Une autre clé n'est pas concernée.
    assert limiteur.autoriser("client-b", maintenant=2.0) == (True, 0)
    # Après expiration du premier événement, une place se libère.
    assert limiteur.autoriser("client-a", maintenant=10.5) == (True, 0)
    limiteur.reinitialiser()
    assert limiteur.autoriser("client-a", maintenant=10.6) == (True, 0)


def test_parametres_invalides_refuses() -> None:
    try:
        LimiteurDebit(0, 60)
    except ValueError as exc:
        assert "max_requetes" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("LimiteurDebit(0, 60) devait échouer")
    try:
        LimiteurDebit(10, 0)
    except ValueError as exc:
        assert "fenetre_secondes" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("LimiteurDebit(10, 0) devait échouer")


def test_middleware_renvoie_429_avec_retry_after_et_en_tetes() -> None:
    application = create_app(
        charger_settings(
            environment="ci",
            rate_limit_requests=3,
            rate_limit_window_seconds=60,
        )
    )
    with TestClient(application) as client:
        for _ in range(3):
            assert client.get("/").status_code == 200
        bloque = client.get("/")
        assert bloque.status_code == 429
        assert int(bloque.headers["retry-after"]) >= 1
        assert bloque.headers["x-ratelimit-limit"] == "3"
        assert "Trop de requêtes" in bloque.json()["detail"]
        # Les en-têtes de sécurité et de corrélation restent présents sur le 429.
        assert bloque.headers["x-content-type-options"] == "nosniff"
        assert bloque.headers["x-frame-options"] == "DENY"
        assert bloque.headers["content-security-policy"]
        assert bloque.headers["x-correlation-id"]

        # La santé reste joignable malgré la limite atteinte.
        for _ in range(5):
            assert client.get("/health").status_code == 200


def test_limitation_desactivable_par_configuration() -> None:
    application = create_app(
        charger_settings(
            environment="ci",
            rate_limit_enabled=False,
            rate_limit_requests=1,
            rate_limit_window_seconds=60,
        )
    )
    with TestClient(application) as client:
        for _ in range(4):
            assert client.get("/").status_code == 200
