"""Tests des logs JSON et de la propagation du correlation_id."""

from __future__ import annotations

import io
import json
import logging

from app.logging_config import (
    CorrelationIdFilter,
    JsonFormatter,
    configurer_logs,
    get_correlation_id,
    reset_correlation_id,
    set_correlation_id,
)
from app.main import create_app
from fastapi.testclient import TestClient

from conftest import charger_settings


def test_formatter_json_avec_correlation_id_et_extras() -> None:
    formatter = JsonFormatter()
    enregistrement = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Bonjour",
        args=(),
        exc_info=None,
    )
    enregistrement.correlation_id = "corr-formatter"
    enregistrement.run_id = 42
    enregistrement.event = "test"
    ligne = formatter.format(enregistrement)
    charge = json.loads(ligne)
    assert charge["message"] == "Bonjour"
    assert charge["correlation_id"] == "corr-formatter"
    assert charge["run_id"] == 42
    assert charge["event"] == "test"
    assert charge["level"] == "INFO"
    assert "timestamp" in charge
    assert ligne.count("\n") == 0


def test_contexte_correlation_id_pose_et_restaure() -> None:
    assert get_correlation_id() is None
    jeton = set_correlation_id("corr-1")
    assert get_correlation_id() == "corr-1"
    reset_correlation_id(jeton)
    assert get_correlation_id() is None


def test_filtre_ajoute_le_correlation_id_courant() -> None:
    jeton = set_correlation_id("corr-filtre")
    try:
        filtre = CorrelationIdFilter()
        enregistrement = logging.LogRecord(
            name="app.test",
            level=logging.WARNING,
            pathname=__file__,
            lineno=1,
            msg="Alerte",
            args=(),
            exc_info=None,
        )
        assert filtre.filter(enregistrement) is True
        assert enregistrement.correlation_id == "corr-filtre"  # type: ignore[attr-defined]
    finally:
        reset_correlation_id(jeton)


def test_configurer_logs_emet_du_json_sur_le_flux() -> None:
    flux = io.StringIO()
    logger = configurer_logs("INFO", stream=flux)
    jeton = set_correlation_id("corr-flux")
    try:
        logger.info("Ligne de test", extra={"event": "unit", "run_id": 7})
    finally:
        reset_correlation_id(jeton)
    lignes = [ligne for ligne in flux.getvalue().splitlines() if ligne.strip()]
    assert lignes
    charge = json.loads(lignes[-1])
    assert charge["message"] == "Ligne de test"
    assert charge["correlation_id"] == "corr-flux"
    assert charge["event"] == "unit"
    assert charge["run_id"] == 7


def test_middleware_propage_l_entete_correlation_id() -> None:
    app = create_app(charger_settings(environment="ci"))
    with TestClient(app) as client:
        avec_entete = client.get("/health", headers={"X-Correlation-ID": "req-abc"})
        assert avec_entete.status_code == 200
        assert avec_entete.headers["X-Correlation-ID"] == "req-abc"

        sans_entete = client.get("/health")
        assert sans_entete.status_code == 200
        genere = sans_entete.headers["X-Correlation-ID"]
        assert len(genere) == 32


def test_logs_http_contiennent_le_correlation_id_de_la_requete() -> None:
    app = create_app(charger_settings(environment="ci"))
    flux = io.StringIO()
    logger_app = logging.getLogger("app")
    handler = logging.StreamHandler(flux)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(CorrelationIdFilter())
    logger_app.addHandler(handler)
    try:
        with TestClient(app) as client:
            reponse = client.get("/health", headers={"X-Correlation-ID": "req-logs-1"})
            assert reponse.status_code == 200
    finally:
        logger_app.removeHandler(handler)
    lignes = [json.loads(ligne) for ligne in flux.getvalue().splitlines() if ligne.strip()]
    entrees = [ligne for ligne in lignes if ligne.get("logger") == "app.api"]
    assert entrees
    assert all(entree["correlation_id"] == "req-logs-1" for entree in entrees)
    assert any(entree.get("event") == "response" for entree in entrees)
