"""Identify the signed-in user from App Service / Functions built-in auth.

Azure "Easy Auth" handles the OAuth sign-in with the identity provider (GitHub
in this project) before a request reaches our code, then adds the
``X-MS-CLIENT-PRINCIPAL*`` headers. Our code never sees passwords or tokens.
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: str
    name: str
    provider: str


def _lower(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(k).lower(): v for k, v in headers.items()}


def _claims(principal_b64: str) -> dict[str, str]:
    """Decode the base64 JSON principal into a simple {claim type: value} map."""
    try:
        data = json.loads(base64.b64decode(principal_b64))
    except (binascii.Error, ValueError, TypeError):
        return {}
    claims = {}
    for claim in data.get("claims", []):
        typ, val = claim.get("typ"), claim.get("val")
        if typ and val and typ not in claims:
            claims[typ] = val
    return claims


def get_user(
    headers: Mapping[str, str],
    *,
    easy_auth_enabled: bool,
    allow_dev_auth: bool = False,
) -> User | None:
    """Return the current user, or None for an anonymous visitor.

    Security: principal headers are only trusted when Easy Auth is enabled,
    because the platform then removes any copies a client tries to send.
    """
    h = _lower(headers)

    if easy_auth_enabled:
        user_id = h.get("x-ms-client-principal-id", "")
        name = h.get("x-ms-client-principal-name", "")
        provider = h.get("x-ms-client-principal-idp", "")
        principal = h.get("x-ms-client-principal")
        if principal:
            claims = _claims(principal)
            user_id = user_id or claims.get(
                "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier", ""
            )
            name = (
                name
                or claims.get("urn:github:login", "")
                or claims.get("name", "")
                or claims.get(
                    "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name", ""
                )
            )
        if user_id:
            return User(id=f"{provider or 'idp'}:{user_id}", name=name or "user", provider=provider or "idp")
        return None

    if allow_dev_auth:
        dev = h.get("x-dev-user", "")
        if ":" in dev:
            user_id, name = dev.split(":", 1)
            if user_id.strip():
                return User(id=f"dev:{user_id.strip()}", name=name.strip() or "dev", provider="dev")
    return None
