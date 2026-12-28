"""Bearer auth for Muse bridge API."""

from __future__ import annotations

from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


def bridge_api_keys() -> set[str]:
    keys: set[str] = set()
    for attr in ("SBTY_BRIDGE_API_KEY", "SBTY_BRIDGE_API_KEY_PREVIOUS"):
        val = (getattr(settings, attr, None) or "").strip()
        if val:
            keys.add(val)
    return keys


class BridgeApiKeyAuthentication(BaseAuthentication):
    def authenticate(self, request):
        auth = (request.META.get("HTTP_AUTHORIZATION") or "").strip()
        if not auth.lower().startswith("bearer "):
            raise AuthenticationFailed("Missing bridge API key")
        token = auth[7:].strip()
        if not token:
            raise AuthenticationFailed("Invalid bridge API key")
        allowed = bridge_api_keys()
        if not allowed:
            raise AuthenticationFailed("Bridge API is not configured")
        if token not in allowed:
            raise AuthenticationFailed("Invalid bridge API key")
        return (None, token)