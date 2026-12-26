"""Tests unitaires de l'extracteur API REST (pagination et retry borné)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from app.extractors import (
    ApiConfig,
    ApiExtractionError,
    ApiHttpError,
    ApiRetryExhausted,
    api_config_from_settings,
    extraire_pages,
)

from conftest import charger_settings


def _config(**surcharges: Any) -> ApiConfig:
    valeurs: dict[str, Any] = {
        "base_url": "https://api.test",
        "endpoint": "/ventes",
        "page_size": 2,
        "max_attempts": 3,
        "retry_base_delay": 0.5,
        "max_retry_after": 10.0,
        "timeout_seconds": 1.0,
    }
    valeurs.update(surcharges)
    return ApiConfig(**valeurs)


def _executer(
    config: ApiConfig, handler: Callable[[httpx.Request], httpx.Response]
) -> tuple[list[Any], str, int, list[float], list[httpx.Request]]:
    sleeps: list[float] = []
    requetes: list[httpx.Request] = []

    def handler_enregistre(request: httpx.Request) -> httpx.Response:
        requetes.append(request)
        return handler(request)

    transport = httpx.MockTransport(handler_enregistre)
    with httpx.Client(transport=transport) as client:
        pages, raison, essais = extraire_pages(config, client, sleep_func=sleeps.append)
    return pages, raison, essais, sleeps, requetes


def test_pagination_classique_jusqu_a_la_derniere_page() -> None:
    donnees = {
        1: [{"id": 1}, {"id": 2}],
        2: [{"id": 3}, {"id": 4}],
        3: [{"id": 5}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        assert request.url.params["page_size"] == "2"
        return httpx.Response(200, json={"data": donnees.get(page, [])})

    pages, raison, essais, sleeps, requetes = _executer(_config(), handler)
    assert [page.number for page in pages] == [1, 2, 3]
    assert sum(len(page.items) for page in pages) == 5
    assert raison == "short_page"
    assert essais == 3
    assert sleeps == []
    assert [request.url.params["page"] for request in requetes] == ["1", "2", "3"]
    assert pages[0].columns == ["id"]
    assert len(pages[0].checksum_sha256) == 64


def test_arret_sur_page_vide() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params["page"])
        if page == 1:
            return httpx.Response(200, json={"items": [{"id": 1}, {"id": 2}]})
        return httpx.Response(200, json={"items": []})

    pages, raison, essais, _, requetes = _executer(_config(), handler)
    assert len(pages) == 2
    assert sum(len(page.items) for page in pages) == 2
    assert raison == "empty_page"
    assert essais == 2
    assert len(requetes) == 2


def test_arret_sur_nombre_maximum_de_pages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [{"id": 1}, {"id": 2}]})

    pages, raison, essais, _, requetes = _executer(_config(max_pages=2), handler)
    assert len(pages) == 2
    assert raison == "max_pages"
    assert essais == 2
    assert len(requetes) == 2


def test_pagination_par_curseur() -> None:
    reponses: dict[str | None, dict[str, Any]] = {
        None: {"items": [{"id": 1}], "next_cursor": "c1"},
        "c1": {"items": [{"id": 2}], "next_cursor": "c2"},
        "c2": {"items": [{"id": 3}], "next_cursor": None},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        curseur = request.url.params.get("cursor")
        return httpx.Response(200, json=reponses[curseur])

    config = _config(pagination="cursor")
    pages, raison, essais, _, requetes = _executer(config, handler)
    assert [page.items[0]["id"] for page in pages] == [1, 2, 3]
    assert raison == "no_next_cursor"
    assert essais == 3
    assert [request.url.params.get("cursor") for request in requetes] == [None, "c1", "c2"]


def test_pagination_par_curseur_chemin_imbrique() -> None:
    reponses: dict[str | None, dict[str, Any]] = {
        None: {"records": [{"id": 1}], "meta": {"next_cursor": "x1"}},
        "x1": {"records": [{"id": 2}], "meta": {"next_cursor": ""}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=reponses[request.url.params.get("cursor")])

    config = _config(pagination="cursor", next_cursor_key="meta.next_cursor")
    pages, raison, _, _, _ = _executer(config, handler)
    assert [page.items[0]["id"] for page in pages] == [1, 2]
    assert raison == "no_next_cursor"


def test_curseur_inchange_arrete_la_boucle() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [{"id": 1}], "next_cursor": "same"})

    config = _config(pagination="cursor")
    pages, raison, essais, _, requetes = _executer(config, handler)
    assert len(pages) == 2
    assert raison == "cursor_unchanged"
    assert essais == 2
    assert len(requetes) == 2
    assert requetes[1].url.params["cursor"] == "same"


def test_429_respecte_retry_after() -> None:
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        if appels["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1.5"})
        return httpx.Response(200, json={"items": [{"id": 1}]})

    pages, raison, essais, sleeps, _ = _executer(_config(), handler)
    assert len(pages) == 1
    assert raison == "short_page"
    assert essais == 2
    assert sleeps == [1.5]
    assert pages[0].attempts == 2


def test_500_puis_succes_avec_temporisation_croissante() -> None:
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        if appels["n"] == 1:
            return httpx.Response(500)
        return httpx.Response(200, json={"items": [{"id": 1}]})

    pages, raison, essais, sleeps, _ = _executer(_config(), handler)
    assert len(pages) == 1
    assert raison == "short_page"
    assert essais == 2
    assert sleeps == [0.5]


def test_500_deux_fois_puis_succes_temporisation_doublee() -> None:
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        if appels["n"] <= 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"items": [{"id": 1}]})

    _, _, essais, sleeps, _ = _executer(_config(), handler)
    assert essais == 3
    assert sleeps == [0.5, 1.0]


def test_retry_epuise_echoue_apres_max_essais() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(ApiRetryExhausted) as erreur:
        _executer(_config(max_attempts=3), handler)
    assert erreur.value.attempts == 3
    assert erreur.value.last_status == 500


def test_erreur_4xx_definitive_sans_retry() -> None:
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        return httpx.Response(400, json={"erreur": "requete invalide"})

    sleeps: list[float] = []
    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as client, pytest.raises(ApiHttpError) as erreur:
        extraire_pages(_config(), client, sleep_func=sleeps.append)
    assert erreur.value.status_code == 400
    assert appels["n"] == 1
    assert sleeps == []


def test_erreur_reseau_retentee_puis_succes() -> None:
    appels = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        appels["n"] += 1
        if appels["n"] == 1:
            raise httpx.ConnectError("connexion refusée", request=request)
        return httpx.Response(200, json={"items": [{"id": 1}]})

    pages, _, essais, sleeps, _ = _executer(_config(), handler)
    assert len(pages) == 1
    assert essais == 2
    assert sleeps == [0.5]


def test_erreur_reseau_epuisee() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("réseau coupé", request=request)

    with pytest.raises(ApiRetryExhausted) as erreur:
        _executer(_config(max_attempts=2), handler)
    assert erreur.value.attempts == 2
    assert erreur.value.last_error is not None
    assert "réseau coupé" in erreur.value.last_error


def test_reponse_sans_liste_refusee() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": "aucune liste"})

    with pytest.raises(ApiExtractionError, match="liste d'items"):
        _executer(_config(), handler)


def test_journalisation_pages_essais_et_raison(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="app.extractors.api")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"items": [{"id": 1}]})

    _executer(_config(), handler)
    messages = "\n".join(enregistrement.getMessage() for enregistrement in caplog.records)
    assert "Page API 1 lue" in messages
    assert "Extraction API arrêtée" in messages
    assert "raison=short_page" in messages
    assert "essais=1" in messages


def test_config_depuis_settings_jeton_masque() -> None:
    settings = charger_settings(
        api_base_url="https://api.test",
        api_token="jeton-test-secret",
    )
    assert "jeton-test-secret" not in str(settings)
    config = api_config_from_settings(
        settings,
        endpoint="/ventes",
        params={"statut": "valide"},
        pagination="cursor",
    )
    assert config.base_url == "https://api.test"
    assert config.headers == {"Authorization": "Bearer jeton-test-secret"}
    assert config.params == {"statut": "valide"}
    assert config.pagination == "cursor"
    assert config.max_pages == settings.api_max_pages
    assert config.max_attempts == settings.api_max_attempts


def test_config_depuis_settings_sans_url_refusee() -> None:
    settings = charger_settings(api_base_url=None)
    with pytest.raises(ApiExtractionError, match="DATAFLOW_API_BASE_URL"):
        api_config_from_settings(settings)


def test_config_invalide_refusee() -> None:
    with pytest.raises(ValueError, match="page_size"):
        _config(page_size=0)
    with pytest.raises(ValueError, match="max_attempts"):
        _config(max_attempts=0)
    with pytest.raises(ValueError, match="base_url"):
        _config(base_url="  ")
