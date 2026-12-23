"""Asks for approval on Telegram, then posts the reel with the official IG Graph API."""
from __future__ import annotations

import time
from pathlib import Path

import httpx
import yaml

from app.core.kill import guard
from app.core.log import log
from app.core.telegram import _env, send

WAIT_MINUTES = 30


def _telegram(method: str, **params) -> object:
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/{method}"
    try:
        r = httpx.post(url, json=params, timeout=60)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram request failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
    return r.json()["result"]


def wait_for_yes() -> bool:
    chat = str(_env("TELEGRAM_CHAT_ID"))
    asked = _telegram("sendMessage", chat_id=chat,
                      text=f"Post this reel? Reply YES or NO within {WAIT_MINUTES} minutes.")
    offset, end = 0, time.time() + WAIT_MINUTES * 60
    while time.time() < end:
        try:
            updates = _telegram("getUpdates", offset=offset, timeout=30)
        except RuntimeError as e:
            log.warning("approval check failed: %s", e)
            time.sleep(10)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            if (str(m.get("chat", {}).get("id")) != chat
                    or m.get("message_id", 0) <= asked["message_id"]):
                continue
            answer = m.get("text", "").strip().upper()
            if answer in ("YES", "NO"):
                _telegram("getUpdates", offset=offset, timeout=0)
                return answer == "YES"
    return False


def _check(r: httpx.Response) -> dict:
    if r.status_code != 200:
        raise RuntimeError(f"Instagram HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def post_reel(video: Path, caption: str) -> str:
    version = yaml.safe_load(Path("config.yaml").read_text())["instagram"]["graph_version"]
    graph = f"https://graph.facebook.com/{version}"
    token, user = _env("IG_LONG_TOKEN"), _env("IG_USER_ID")
    auth = {"Authorization": f"Bearer {token}"}

    box = _check(httpx.post(f"{graph}/{user}/media", headers=auth, timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": caption}))["id"]

    _check(httpx.post(
        f"https://rupload.facebook.com/ig-api-upload/{version}/{box}",
        headers={"Authorization": f"OAuth {token}", "offset": "0",
                 "file_size": str(video.stat().st_size)},
        content=video.read_bytes(), timeout=600))

    for _ in range(30):
        time.sleep(20)
        status = _check(httpx.get(f"{graph}/{box}", headers=auth, timeout=60,
                                  params={"fields": "status_code,status"}))
        if status["status_code"] == "FINISHED":
            break
        if status["status_code"] == "ERROR":
            raise RuntimeError(f"Instagram rejected the video: {status.get('status')}")
    else:
        raise RuntimeError("Instagram took too long to process the video")

    guard("publish_reel")  # kill switch check right before posting
    return _check(httpx.post(f"{graph}/{user}/media_publish", headers=auth, timeout=60,
                             data={"creation_id": box}))["id"]


def approve_and_publish(video: Path, caption: str) -> None:
    guard("publish_reel")
    if not wait_for_yes():
        send("Skipped. Nothing was posted.")
        return
    if yaml.safe_load(Path("config.yaml").read_text())["app"].get("dry_run", True):
        send("Approved. Test mode is ON, so nothing was posted.")
        return
    try:
        media_id = post_reel(video, caption)
    except Exception as e:
        send(f"Posting FAILED: {str(e)[:500]}")
        raise
    log.info("reel published: %s", media_id)
    send("Posted to Instagram.")
