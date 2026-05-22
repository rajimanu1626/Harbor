"""Sentry + stdout logging setup for Harbor."""

import logging
import sys

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from app.config import settings


def init_sentry() -> None:
    if not settings.sentry_dsn:
        return

    sentry_logging = LoggingIntegration(
        level=logging.INFO,
        event_level=logging.ERROR,
        sentry_logs_level=logging.DEBUG,
    )

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        send_default_pii=settings.sentry_send_pii,
        enable_logs=True,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        profile_session_sample_rate=settings.sentry_profiles_sample_rate,
        profile_lifecycle="trace",
        integrations=[
            sentry_logging,
            StarletteIntegration(),
            FastApiIntegration(),
        ],
    )

    if settings.sentry_capture_startup_event:
        import sentry_sdk as _sdk

        _sdk.logger.info(
            "Harbor Sentry logging enabled",
            attributes={
                "harbor_startup": True,
                "environment": settings.sentry_environment,
            },
        )
        _sdk.capture_message(
            "Harbor API started - Sentry connected",
            level="info",
        )
        _sdk.flush(timeout=5)


def setup_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        stream=sys.stdout,
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
