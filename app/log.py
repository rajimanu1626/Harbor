"""App-wide logging: stdout + Sentry structured logs via stdlib integration."""

import logging
from typing import Any

import sentry_sdk

from app.logging_config import get_logger


def _coerce_attrs(attrs: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Sentry Logs only accept scalar attribute values."""
    out: dict[str, str | int | float | bool] = {}
    for k, v in attrs.items():
        if isinstance(v, (str, int, float, bool)):
            out[k] = v
        elif v is None:
            out[k] = ""
        else:
            out[k] = str(v)
    return out


class AppLogger:
    """Logs to stdout; Sentry Logs via LoggingIntegration (enable_logs=True)."""

    def __init__(self, name: str) -> None:
        self._logger = get_logger(name)

    def _emit(self, level: str, msg: str, **attrs: Any) -> None:
        lvl = getattr(logging, level.upper(), logging.INFO)
        if attrs:
            self._logger.log(lvl, msg, extra=_coerce_attrs(attrs))
        else:
            self._logger.log(lvl, msg)

    def debug(self, msg: str, **attrs: Any) -> None:
        self._emit("debug", msg, **attrs)

    def info(self, msg: str, **attrs: Any) -> None:
        self._emit("info", msg, **attrs)

    def warning(self, msg: str, **attrs: Any) -> None:
        self._emit("warning", msg, **attrs)

    def error(self, msg: str, **attrs: Any) -> None:
        self._emit("error", msg, **attrs)

    def exception(self, msg: str, **attrs: Any) -> None:
        if attrs:
            self._logger.exception(msg, extra=_coerce_attrs(attrs))
        else:
            self._logger.exception(msg)


def logger(name: str) -> AppLogger:
    return AppLogger(name)


def flush_sentry(timeout: float = 3.0) -> None:
    if sentry_sdk.is_initialized():
        sentry_sdk.flush(timeout=timeout)
