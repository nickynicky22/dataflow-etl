"""Extracteur générique d'API REST paginée avec retry borné (F03).

Gère deux modes de pagination (numéro de page ou curseur), un retry borné sur
les erreurs réseau, 429 et 5xx (jamais sur les autres 4xx), respecte
``Retry-After`` et rattache chaque page extraite à un ``pipeline_run`` et à un
``import_file`` avec un checksum SHA-256 par page.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from hashlib import sha256
from typing import Any, Literal

import httpx2 as httpx
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.extractors.file_reader import checksum_ligne
from app.models import ImportFile, PipelineRun, RawRecord
from app.runs.journal import ajouter_log_run

logger = logging.getLogger("app.extractors.api")

ModePagination = Literal["page", "cursor"]
RaisonArret = Literal[
    "empty_page",
    "short_page",
    "no_next_cursor",
    "cursor_unchanged",
    "max_pages",
]


class ApiExtractionError(ValueError):
    """Erreur d'extraction API."""


class ApiHttpError(ApiExtractionError):
    """Réponse HTTP définitive non exploitable (aucun nouvel essai)."""

    def __init__(self, message: str, *, status_code: int, url: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class ApiRetryExhausted(ApiExtractionError):
    """Nombre maximal d'essais atteint sans réponse exploitable."""

    def __init__(
        self,
        message: str,
        *,
        attempts: int,
        last_status: int | None = None,
        last_error: str | None = None,
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.last_status = last_status
        self.last_error = last_error


@dataclass(frozen=True)
class ApiConfig:
    """Configuration d'un point d'accès REST paginé.

    Les en-têtes d'authentification viennent de la configuration ; aucun secret
    n'est codé en dur.
    """

    base_url: str
    endpoint: str = ""
    params: Mapping[str, str | int] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    page_size: int = 100
    pagination: ModePagination = "page"
    page_param: str = "page"
    page_size_param: str = "page_size"
    start_page: int = 1
    cursor_param: str = "cursor"
    next_cursor_key: str = "next_cursor"
    items_key: str | None = None
    max_pages: int = 100
    max_attempts: int = 4
    retry_base_delay: float = 0.5
    max_retry_after: float = 60.0
    timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.base_url.strip():
            raise ValueError("base_url ne peut pas être vide")
        if self.page_size < 1:
            raise ValueError("page_size doit être >= 1")
        if self.max_pages < 1:
            raise ValueError("max_pages doit être >= 1")
        if self.max_attempts < 1:
            raise ValueError("max_attempts doit être >= 1")
        if self.start_page < 1:
            raise ValueError("start_page doit être >= 1")
        if self.retry_base_delay < 0:
            raise ValueError("retry_base_delay doit être >= 0")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds doit être > 0")


@dataclass
class ApiPage:
    """Une page extraite (liste d'items normalisés en dictionnaires)."""

    number: int
    items: list[dict[str, Any]]
    checksum_sha256: str
    size_bytes: int
    attempts: int
    columns: list[str]


@dataclass
class ApiExtractionReport:
    """Rapport d'extraction d'une API paginée."""

    endpoint: str
    status: str = "success"
    pages_read: int = 0
    pages_new: int = 0
    pages_duplicate: int = 0
    rows_received: int = 0
    rows_inserted: int = 0
    attempts_total: int = 0
    stop_reason: str = ""
    page_checksums: list[str] = field(default_factory=list)
    pages: list[dict[str, Any]] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convertit le rapport en dictionnaire sérialisable."""
        return {
            "endpoint": self.endpoint,
            "status": self.status,
            "pages_read": self.pages_read,
            "pages_new": self.pages_new,
            "pages_duplicate": self.pages_duplicate,
            "rows_received": self.rows_received,
            "rows_inserted": self.rows_inserted,
            "attempts_total": self.attempts_total,
            "stop_reason": self.stop_reason,
            "page_checksums": list(self.page_checksums),
            "pages": list(self.pages),
            "message": self.message,
        }


def api_config_from_settings(
    settings: Settings,
    *,
    endpoint: str = "",
    params: Mapping[str, str | int] | None = None,
    pagination: ModePagination = "page",
    page_size: int = 100,
    items_key: str | None = None,
    next_cursor_key: str = "next_cursor",
) -> ApiConfig:
    """Construit une configuration API depuis les Settings (jeton en SecretStr)."""
    if not settings.api_base_url:
        raise ApiExtractionError("DATAFLOW_API_BASE_URL n'est pas configurée")
    headers: dict[str, str] = {}
    jeton: SecretStr | None = settings.api_token
    if jeton is not None and jeton.get_secret_value():
        valeur = jeton.get_secret_value()
        schema = settings.api_auth_scheme.strip()
        headers[settings.api_auth_header] = f"{schema} {valeur}" if schema else valeur
    return ApiConfig(
        base_url=settings.api_base_url,
        endpoint=endpoint,
        params=dict(params or {}),
        headers=headers,
        page_size=page_size,
        pagination=pagination,
        next_cursor_key=next_cursor_key,
        items_key=items_key,
        max_pages=settings.api_max_pages,
        max_attempts=settings.api_max_attempts,
        retry_base_delay=settings.api_retry_base_delay,
        timeout_seconds=settings.api_timeout_seconds,
    )


def _lire_chemin(donnees: Any, chemin: str) -> Any:
    """Lit une clé simple ou un chemin pointé (ex. ``meta.next_cursor``)."""
    courant: Any = donnees
    for cle in chemin.split("."):
        if not isinstance(courant, dict) or cle not in courant:
            return None
        courant = courant[cle]
    return courant


def _extraire_items(donnees: Any, items_key: str | None) -> list[Any]:
    """Extrait la liste d'items d'une réponse JSON."""
    if items_key is not None:
        valeur = _lire_chemin(donnees, items_key)
        if not isinstance(valeur, list):
            raise ApiExtractionError(f"Champ liste introuvable ou invalide : {items_key!r}")
        return list(valeur)
    if isinstance(donnees, list):
        return list(donnees)
    if isinstance(donnees, dict):
        for cle in ("data", "items", "results", "records"):
            valeur = donnees.get(cle)
            if isinstance(valeur, list):
                return list(valeur)
    raise ApiExtractionError("Impossible de trouver une liste d'items dans la réponse JSON")


def _retry_after_secondes(valeur: str | None) -> float | None:
    """Convertit Retry-After (secondes ou date HTTP) en délai en secondes."""
    if valeur is None:
        return None
    texte = valeur.strip()
    if not texte:
        return None
    secondes: float
    try:
        secondes = float(texte)
    except ValueError:
        try:
            date_limite = parsedate_to_datetime(texte)
        except (TypeError, ValueError):
            return None
        if date_limite.tzinfo is None:
            date_limite = date_limite.replace(tzinfo=UTC)
        secondes = float((date_limite - datetime.now(UTC)).total_seconds())
    return max(secondes, 0.0)


def _delai_exponentiel(config: ApiConfig, tentative: int) -> float:
    return config.retry_base_delay * (2.0 ** (tentative - 1))


def _requete_avec_retry(
    client: httpx.Client,
    config: ApiConfig,
    *,
    url: str,
    params: Mapping[str, str | int],
    sleep_func: Callable[[float], None],
) -> tuple[httpx.Response, int]:
    """Exécute une requête GET avec retry borné.

    Renvoie (réponse, nombre d'essais). Lève ApiHttpError sur 4xx définitif et
    ApiRetryExhausted quand les essais sont épuisés.
    """
    derniere_erreur: str | None = None
    dernier_statut: int | None = None
    for tentative in range(1, config.max_attempts + 1):
        try:
            reponse = client.request(
                "GET",
                url,
                params=params,
                headers=dict(config.headers),
                timeout=config.timeout_seconds,
            )
        except httpx.TransportError as exc:
            derniere_erreur = str(exc)
            dernier_statut = None
            if tentative >= config.max_attempts:
                raise ApiRetryExhausted(
                    f"Échec réseau après {tentative} essai(s) : {exc}",
                    attempts=tentative,
                    last_error=str(exc),
                ) from exc
            delai = _delai_exponentiel(config, tentative)
            logger.warning(
                "Erreur réseau (essai %d/%d) sur %s : %s ; nouvel essai dans %.3fs",
                tentative,
                config.max_attempts,
                url,
                exc,
                delai,
            )
            if delai > 0:
                sleep_func(delai)
            continue

        statut = reponse.status_code
        if 200 <= statut < 300:
            return reponse, tentative

        if statut == 429 or 500 <= statut < 600:
            dernier_statut = statut
            derniere_erreur = f"HTTP {statut}"
            if tentative >= config.max_attempts:
                raise ApiRetryExhausted(
                    f"Réponse HTTP {statut} après {tentative} essai(s) sur {url}",
                    attempts=tentative,
                    last_status=statut,
                )
            retry_after = _retry_after_secondes(reponse.headers.get("Retry-After"))
            if retry_after is not None:
                delai = min(retry_after, config.max_retry_after)
                origine = "Retry-After"
            else:
                delai = _delai_exponentiel(config, tentative)
                origine = "temporisation croissante"
            logger.warning(
                "Réponse HTTP %d (essai %d/%d) sur %s ; nouvel essai dans %.3fs (%s)",
                statut,
                tentative,
                config.max_attempts,
                url,
                delai,
                origine,
            )
            if delai > 0:
                sleep_func(delai)
            continue

        raise ApiHttpError(
            f"Réponse HTTP {statut} définitive sur {url} (aucun nouvel essai)",
            status_code=statut,
            url=url,
        )

    raise ApiRetryExhausted(
        f"Extraction abandonnée après {config.max_attempts} essai(s) sur {url}",
        attempts=config.max_attempts,
        last_status=dernier_statut,
        last_error=derniere_erreur,
    )


def _construire_url(config: ApiConfig) -> str:
    if not config.endpoint:
        return config.base_url
    return f"{config.base_url.rstrip('/')}/{config.endpoint.lstrip('/')}"


def _normaliser_item(item: Any) -> dict[str, Any]:
    if isinstance(item, dict):
        return {str(cle): valeur for cle, valeur in item.items()}
    return {"value": item}


def extraire_pages(
    config: ApiConfig,
    client: httpx.Client,
    *,
    sleep_func: Callable[[float], None] = time.sleep,
) -> tuple[list[ApiPage], RaisonArret, int]:
    """Lit toutes les pages d'une API selon la configuration.

    Renvoie (pages, raison d'arrêt, total des essais).
    """
    url = _construire_url(config)
    pages: list[ApiPage] = []
    essais_total = 0
    raison: RaisonArret = "max_pages"

    if config.pagination == "page":
        valeur_page = config.start_page
        while True:
            params: dict[str, str | int] = dict(config.params)
            params[config.page_param] = valeur_page
            params[config.page_size_param] = config.page_size
            reponse, essais = _requete_avec_retry(
                client, config, url=url, params=params, sleep_func=sleep_func
            )
            essais_total += essais
            try:
                donnees = reponse.json()
            except ValueError as exc:
                raise ApiExtractionError(f"Réponse JSON invalide sur {url} : {exc}") from exc
            items_bruts = _extraire_items(donnees, config.items_key)
            page = _construire_page(len(pages) + 1, items_bruts, essais)
            pages.append(page)
            logger.info(
                "Page API %d lue : %d ligne(s), %d essai(s), checksum=%s",
                page.number,
                len(page.items),
                essais,
                page.checksum_sha256,
            )
            if not page.items:
                raison = "empty_page"
                break
            if len(page.items) < config.page_size:
                raison = "short_page"
                break
            if len(pages) >= config.max_pages:
                raison = "max_pages"
                break
            valeur_page += 1
    else:
        curseur: str | None = None
        while True:
            params = dict(config.params)
            if curseur is not None:
                params[config.cursor_param] = curseur
            reponse, essais = _requete_avec_retry(
                client, config, url=url, params=params, sleep_func=sleep_func
            )
            essais_total += essais
            try:
                donnees = reponse.json()
            except ValueError as exc:
                raise ApiExtractionError(f"Réponse JSON invalide sur {url} : {exc}") from exc
            items_bruts = _extraire_items(donnees, config.items_key)
            page = _construire_page(len(pages) + 1, items_bruts, essais)
            pages.append(page)
            logger.info(
                "Page API %d lue (curseur) : %d ligne(s), %d essai(s), checksum=%s",
                page.number,
                len(page.items),
                essais,
                page.checksum_sha256,
            )
            if not page.items:
                raison = "empty_page"
                break
            curseur_suivant_brut = _lire_chemin(donnees, config.next_cursor_key)
            curseur_suivant = (
                str(curseur_suivant_brut)
                if curseur_suivant_brut is not None and str(curseur_suivant_brut) != ""
                else None
            )
            if curseur_suivant is None:
                raison = "no_next_cursor"
                break
            if curseur_suivant == curseur:
                raison = "cursor_unchanged"
                break
            if len(pages) >= config.max_pages:
                raison = "max_pages"
                break
            curseur = curseur_suivant

    logger.info(
        "Extraction API arrêtée : pages=%d lignes=%d essais=%d raison=%s",
        len(pages),
        sum(len(page.items) for page in pages),
        essais_total,
        raison,
    )
    return pages, raison, essais_total


def _construire_page(number: int, items_bruts: list[Any], essais: int) -> ApiPage:
    canonique = json.dumps(items_bruts, sort_keys=True, ensure_ascii=False, default=str)
    contenu = canonique.encode("utf-8")
    items = [_normaliser_item(item) for item in items_bruts]
    colonnes: list[str] = []
    for item in items:
        for cle in item:
            if cle not in colonnes:
                colonnes.append(cle)
    return ApiPage(
        number=number,
        items=items,
        checksum_sha256=sha256(contenu).hexdigest(),
        size_bytes=len(contenu),
        attempts=essais,
        columns=colonnes,
    )


def _libelle_fichier(config: ApiConfig, page: ApiPage) -> str:
    base = config.endpoint.strip("/").replace("/", "_") or "api"
    nom = f"{base}_page_{page.number:05d}.json"
    return nom[:255]


def extract_api(
    config: ApiConfig,
    session: Session,
    *,
    run_id: int | None = None,
    client: httpx.Client | None = None,
    sleep_func: Callable[[float], None] = time.sleep,
) -> ApiExtractionReport:
    """Extrait une API paginée et enregistre chaque page en zone brute.

    Chaque page non vide crée un ``import_file`` rattaché à ``run_id`` (si
    fourni) avec un checksum SHA-256 unique ; une page déjà présente est
    ignorée (statut ``duplicate``). Le ``pipeline_run`` est mis à jour avec les
    volumes et le statut final.
    """
    client_fourni = client is not None
    http_client = client or httpx.Client(
        headers=dict(config.headers),
        timeout=config.timeout_seconds,
        follow_redirects=True,
    )
    run: PipelineRun | None = None
    if run_id is not None:
        run = session.get(PipelineRun, run_id)
        if run is None:
            raise ApiExtractionError(f"pipeline_run introuvable : {run_id}")
        run.status = "running"
        if run.started_at is None:
            run.started_at = datetime.now(UTC)
        session.commit()

    try:
        pages, raison, essais_total = extraire_pages(config, http_client, sleep_func=sleep_func)
        rapport = ApiExtractionReport(
            endpoint=config.endpoint,
            pages_read=len(pages),
            attempts_total=essais_total,
            stop_reason=raison,
        )
        for page in pages:
            rapport.page_checksums.append(page.checksum_sha256)
            rapport.rows_received += len(page.items)
            if not page.items:
                continue
            existant = session.scalar(
                select(ImportFile).where(ImportFile.checksum_sha256 == page.checksum_sha256)
            )
            if existant is not None:
                rapport.pages_duplicate += 1
                rapport.pages.append(
                    {
                        "page": page.number,
                        "rows": len(page.items),
                        "checksum_sha256": page.checksum_sha256,
                        "status": "duplicate",
                        "file_id": existant.id,
                    }
                )
                logger.info(
                    "Page API %d déjà importée (checksum %s) : ignorée",
                    page.number,
                    page.checksum_sha256,
                )
                continue
            fichier = ImportFile(
                run_id=run_id,
                checksum_sha256=page.checksum_sha256,
                filename=_libelle_fichier(config, page),
                extension="json",
                size_bytes=page.size_bytes,
                encoding="utf-8",
                delimiter=None,
                sheet_name=None,
                status="imported",
                rows_read=len(page.items),
                rows_inserted=len(page.items),
                rows_rejected=0,
                columns_detected=page.columns,
            )
            session.add(fichier)
            session.flush()
            for index, item in enumerate(page.items, start=1):
                session.add(
                    RawRecord(
                        file_id=fichier.id,
                        row_number=index,
                        row_checksum=checksum_ligne(item),
                        payload=item,
                    )
                )
            session.commit()
            rapport.pages_new += 1
            rapport.rows_inserted += len(page.items)
            rapport.pages.append(
                {
                    "page": page.number,
                    "rows": len(page.items),
                    "checksum_sha256": page.checksum_sha256,
                    "status": "imported",
                    "file_id": fichier.id,
                }
            )

        rapport.message = (
            f"{rapport.pages_read} page(s) lue(s), {rapport.rows_received} ligne(s) reçue(s), "
            f"{rapport.rows_inserted} ligne(s) insérée(s), arrêt : {raison}"
        )
        logger.info(
            "Extraction API terminée : pages=%d lignes_recues=%d lignes_inserees=%d "
            "essais=%d arret=%s",
            rapport.pages_read,
            rapport.rows_received,
            rapport.rows_inserted,
            rapport.attempts_total,
            rapport.stop_reason,
        )
        if run is not None:
            run.status = "success"
            run.rows_read = rapport.rows_received
            run.rows_inserted = rapport.rows_inserted
            run.rows_rejected = 0
            run.finished_at = datetime.now(UTC)
            run.error_message = None
            ajouter_log_run(
                session,
                run.id,
                "extract",
                (
                    f"Extraction API terminée : {rapport.pages_read} page(s), "
                    f"{rapport.rows_inserted} ligne(s) insérée(s)"
                ),
                details={
                    "pages_read": rapport.pages_read,
                    "pages_new": rapport.pages_new,
                    "pages_duplicate": rapport.pages_duplicate,
                    "rows_inserted": rapport.rows_inserted,
                    "stop_reason": rapport.stop_reason,
                },
            )
            session.commit()
        return rapport
    except ApiExtractionError as exc:
        logger.error("Extraction API en échec : %s", exc)
        if run is not None:
            session.rollback()
            run = session.get(PipelineRun, run_id) if run_id is not None else None
            if run is not None:
                run.status = "failed"
                run.error_message = str(exc)
                run.finished_at = datetime.now(UTC)
                ajouter_log_run(
                    session,
                    run.id,
                    "extract_failed",
                    str(exc),
                    level="error",
                )
                session.commit()
        raise
    finally:
        if not client_fourni:
            http_client.close()
