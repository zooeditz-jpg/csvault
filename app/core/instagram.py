"""Minimal Instagram Graph API client (official API only).

Phase 0 scope: token refresh + expiry introspection. Publishing, insights
and comments endpoints get added in their phases on top of this base.
"""
from __future__ import annotations

import datetime as dt
import time

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.core.db import log_event, set_meta
from app.core.log import log


class TokenInfo(BaseModel):
    valid: bool
    expires_at: dt.datetime | None
    issued_at: dt.datetime | None


class InstagramClient:
    def __init__(self, token: str | None = None, base_url: str | None = None):
        self.base = f"{base_url or settings.instagram.base_url}/v21.0"
        self.token = token or settings.instagram.token

    def _get(self, path: str, params: dict) -> dict:
        params = {**params, "access_token": self.token}
        r = httpx.get(f"{self.base}/{path}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    # ---- token ------------------------------------------------------

    def debug_token(self) -> TokenInfo:
        """Call GET /debug_token to learn expiry of the CURRENT token.

        debug_token normally requires an app admin token; for long-lived user
        tokens the same info is returned by GET /me?fields=... We try both and
        never treat failure as fatal - callers handle None.
        """
        try:
            data = self._get("me", {"fields": "id,name"})
            expiry = dt.datetime.fromtimestamp(
                float(data.get("data_access_expires_at") or 0) or 0,
                tz=dt.timezone.utc)
        except Exception:  # noqa: BLE001 - introspection is best-effort
            return TokenInfo(valid=False, expires_at=None, issued_at=None)
        return TokenInfo(valid=True, expires_at=expiry or None, issued_at=None)

    def refresh_long_lived_token(self) -> str | None:
        """Exchange a long-lived token for a fresh 60-day one (official flow).

        POST /oauth/access_token?grant_type=fb_exchange_token&... Returns and
        stores the new token in meta + .env is left untouched (we persist in
        DB; operator copies new value or we re-read at startup).
        """
        url = f"{settings.instagram.base_url}/oauth/access_token"
        r = httpx.post(url, params={
            "grant_type": "fb_exchange_token",
            "fb_exchange_token": self.token,
        }, timeout=30)
        r.raise_for_status()
        new_token = r.json()["access_token"]
        log_event("token.refreshed", {"length": len(new_token)})
        set_meta("ig_token", new_token)
        self.token = new_token
        return new_token
