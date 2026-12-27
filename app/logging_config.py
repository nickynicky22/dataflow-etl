"""Logs applicatifs JSON et propagation du ``correlation_id``.

Le ``correlation_id`` est porté par une ``ContextVar`` : il est posé par le
middleware HTTP ou par la CLI, puis inclus dans chaque ligne de log JSON et
dans les journaux du run concerné.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, TextIO

_correlation_id: ContextVar[str | None] = ContextVar("dataflow_correlation_id", default=None)

CHAMPS_EXTRA: tuple[str, ...] = ("run_id", "event", "method", "path", "status_code")


def get_correlation_id() -> str | None:
    """Renvoie le corrélation id courant, ou ``None``."""
    return _correlation_id.get()


def set_correlation_id(valeur: str | None) -> Token[str | None]:
    """Pose le corrélation id courant et renvoie le jeton de restauration."""
    return _correlation_id.set(valeur)


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restaure le corrélation id précédent."""
    _correlation_id.reset(token)


def reinitialiser_correlation_id() -> None:
    """Vide le corrélation id courant (utile entre deux tests)."""
    _correlation_id.set(None)


class CorrelationIdFilter(logging.Filter):
    """Ajoute le ``correlation_id`` courant à chaque enregistrement de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id() or "-"
        return True


class JsonFormatter(logging.Formatter):
    """Formate un enregistrement de log en une ligne JSON."""

    def format(self, record: logging.LogRecord) -> str:
        correlation_id = getattr(record, "correlation_id", None) or get_correlation_id() or "-"
        charge: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": correlation_id,
        }
        for champ in CHAMPS_EXTRA:
            if hasattr(record, champ):
                charge[champ] = getattr(record, champ)
        if record.exc_info:
            charge["exception"] = self.formatException(record.exc_info)
        return json.dumps(charge, ensure_ascii=False, default=str)


def configurer_logs(level: str = "INFO", *, stream: TextIO | None = None) -> logging.Logger:
    """Configure le logger ``app`` avec un formateur JSON.

    L'appel est idempotent : un handler JSON déjà posé sur ``app`` est remplacé.
    """
    logger = logging.getLogger("app")
    logger.setLevel(level.upper())
    for handler in list(logger.handlers):
        if getattr(handler, "_dataflow_json", False):
            logger.removeHandler(handler)
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(CorrelationIdFilter())
    handler._dataflow_json = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    return logger
