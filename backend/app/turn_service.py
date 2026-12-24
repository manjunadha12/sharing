"""STUN/TURN ICE server configuration with time-limited Coturn HMAC credentials."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any, List

from app.config import settings


def generate_turn_credentials(user_id: str) -> tuple[str, str]:
    """Generate RFC/Coturn compatible ephemeral HMAC-SHA1 credentials."""
    expiry = int(time.time()) + settings.turn_ttl_seconds
    username = f"{expiry}:{user_id}"
    digest = hmac.new(
        settings.turn_shared_secret.encode("utf-8"),
        username.encode("utf-8"),
        hashlib.sha1,
    ).digest()
    credential = base64.b64encode(digest).decode("utf-8")
    return username, credential


def build_ice_servers(user_id: str) -> tuple[List[dict[str, Any]], bool]:
    servers: List[dict[str, Any]] = []
    if settings.stun_url_list:
        servers.append({"urls": settings.stun_url_list})

    turn_configured = False
    if settings.turn_url_list:
        if settings.turn_shared_secret:
            username, credential = generate_turn_credentials(user_id)
            servers.append(
                {
                    "urls": settings.turn_url_list,
                    "username": username,
                    "credential": credential,
                }
            )
            turn_configured = True
        elif settings.turn_username and settings.turn_credential:
            servers.append(
                {
                    "urls": settings.turn_url_list,
                    "username": settings.turn_username,
                    "credential": settings.turn_credential,
                }
            )
            turn_configured = True

    return servers, turn_configured
