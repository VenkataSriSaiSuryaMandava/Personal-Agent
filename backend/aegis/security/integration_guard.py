"""Fail-closed authorization for connected-account operations."""

import os
import time

from aegis.security.request_storage import public_runtime
from aegis.security.sessions import (
    IDLE_TIMEOUT,
    hash_token,
    valid_token_format,
)
from aegis.storage.settings import _read_settings


class IntegrationDenied(Exception):
    """Connected-account operation is not authorized."""


def require_private_runtime():
    if (
        public_runtime()
        or os.getenv("AEGIS_PUBLIC_DEMO", "0") != "0"
        or os.getenv("AEGIS_DEMO_MODE", "0") != "0"
    ):
        raise IntegrationDenied(
            "Connected accounts are unavailable"
        )


def require_session(
    connection,
    user_id: int,
    token: str,
    *,
    now: int | None = None,
):
    require_private_runtime()

    if not connection.in_transaction:
        raise IntegrationDenied(
            "Authorization transaction required"
        )

    if type(user_id) is not int or user_id != 1:
        raise IntegrationDenied("Owner access required")

    if not valid_token_format(token):
        raise IntegrationDenied("Invalid session")

    now = int(time.time()) if now is None else now

    session = connection.execute("""
        SELECT
            s.id,
            s.created_at,
            s.expires_at,
            s.last_seen_at,
            s.revoked_at,
            u.is_active
        FROM auth_sessions AS s
        JOIN users AS u ON u.id = s.user_id
        WHERE s.token_hash = ?
          AND s.user_id = ?
    """, (hash_token(token), user_id)).fetchone()

    if (
        session is None
        or session["revoked_at"] is not None
        or session["is_active"] != 1
        or now < session["created_at"]
        or now < session["last_seen_at"]
        or now >= session["expires_at"]
        or now - session["last_seen_at"] >= IDLE_TIMEOUT
    ):
        raise IntegrationDenied(
            "Invalid or expired session"
        )

    return session["id"]


def require_integration_permission(
    connection,
    user_id: int,
    token: str,
    *,
    now: int | None = None,
):
    session_id = require_session(
        connection, user_id, token, now=now,
    )

    # Deployment configuration remains a hard limit.
    # Absence of configuration never grants permission.
    if os.getenv("AEGIS_INTEGRATIONS_ENABLED") != "1":
        raise IntegrationDenied(
            "Integrations are disabled"
        )

    if os.getenv("AEGIS_EMERGENCY_STOP", "0") != "0":
        raise IntegrationDenied(
            "Emergency stop is active"
        )

    try:
        settings = _read_settings(connection).settings
    except Exception:
        raise IntegrationDenied(
            "Security settings unavailable"
        ) from None

    if settings.emergency_stop:
        raise IntegrationDenied(
            "Emergency stop is active"
        )

    return session_id
