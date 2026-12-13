"""Validate an Owner session inside an existing transaction."""

from aegis.security.sessions import (
    IDLE_TIMEOUT,
    hash_token,
    valid_token_format,
)
from aegis.services.agents.permissions import CapabilityDenied


def require_session(db, user_id, token, now):
    if (
        type(user_id) is not int
        or user_id != 1
        or not valid_token_format(token)
    ):
        raise CapabilityDenied("Owner session required")

    session = db.execute("""
        SELECT s.user_id, s.expires_at,
               s.last_seen_at, s.revoked_at,
               u.is_active
        FROM auth_sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
    """, (hash_token(token),)).fetchone()

    if (
        session is None
        or session["user_id"] != user_id
        or session["revoked_at"] is not None
        or session["is_active"] != 1
        or now < session["last_seen_at"]
        or now >= session["expires_at"]
        or now - session["last_seen_at"] >= IDLE_TIMEOUT
    ):
        raise CapabilityDenied("Owner session unavailable")
