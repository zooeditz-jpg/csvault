"""One-way Telegram notifications."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import httpx

from app.core.config import settings  # noqa: F401 - loads app config first

# httpx logs full URLs, which would include the bot token
logging.getLogger("httpx").setLevel(logging.WARNING)


def _env(name: str) -> str:
    value = os.getenv(name, "")
    if not value and Path(".env").exists():
        for line in Path(".env").read_text().splitlines():
            key, _, val = line.partition("=")
            if key.strip() == name:
                value = val.strip().strip("\"'")
    if not value:
        raise RuntimeError(f"{name} is not set")
    return value


def send(text: str) -> None:
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/sendMessage"
    body = {"chat_id": _env("TELEGRAM_CHAT_ID"), "text": text[:4000]}
    try:
        r = httpx.post(url, json=body, timeout=30)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram request failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
