"""Telegram approval (reply YES to the video) and posting with the official IG Graph API."""
from __future__ import annotations

import time
from pathlib import Path

import httpx
import yaml

from app.core import state
from app.core.db import init_db
from app.core.kill import guard
from app.core.log import log
from app.core.telegram import _env, send


def _telegram(method: str, **params) -> object:
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/{method}"
    try:
        r = httpx.post(url, json=params, timeout=60)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram request failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
    return r.json()["result"]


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
    """Daily run: send the video and finish. Approval is handled later."""
    guard("publish_reel")
    url = f"https://api.telegram.org/bot{_env('TELEGRAM_BOT_TOKEN')}/sendVideo"
    try:
        with video.open("rb") as f:
            r = httpx.post(url, data={"chat_id": _env("TELEGRAM_CHAT_ID"), "caption": caption[:1024]},
                           files={"video": f}, timeout=300)
    except httpx.HTTPError as e:
        raise RuntimeError(f"Telegram upload failed: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"Telegram HTTP {r.status_code}")
    send("To post: swipe on the video above and reply YES (or NO). You have 24 hours.")


def _download(file_id: str) -> Path:
    info = _telegram("getFile", file_id=file_id)
    r = httpx.get(f"https://api.telegram.org/file/bot{_env('TELEGRAM_BOT_TOKEN')}/{info['file_path']}",
                  timeout=300)
    if r.status_code != 200:
        raise RuntimeError(f"Video download HTTP {r.status_code}")
    path = Path("output/videos/approved.mp4")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r.content)
    return path


def check_replies() -> None:
    """Post every video the owner replied YES to since the last check."""
    chat = str(_env("TELEGRAM_CHAT_ID"))
    done = set()
    updates = _telegram("getUpdates", timeout=0)
    print(f"Replies waiting: {len(updates)}", flush=True)
    for u in updates:
        msg = u.get("message") or {}
        replied = msg.get("reply_to_message") or {}
        print(f"- text={msg.get('text', '')[:10]!r} same_chat={str(msg.get('chat', {}).get('id')) == chat} "
              f"on_video={'video' in replied} has_ad_caption={replied.get('caption', '').startswith('#ad')}",
              flush=True)
        # mark as read first, so a crash can never post the same reply twice
        _telegram("getUpdates", offset=u["update_id"] + 1, limit=1, timeout=0)
        m = u.get("message") or {}
        answer = m.get("text", "").strip().upper()
        if str(m.get("chat", {}).get("id")) != chat or answer not in ("YES", "NO"):
            continue
        original = m.get("reply_to_message") or {}
        if "video" not in original:
            send("Please reply to the video itself: swipe on it, then type YES or NO.")
            continue
        key = original["video"]["file_unique_id"]
        if key in done:
            continue
        done.add(key)
        if answer == "NO":
            send("Skipped. Nothing was posted.")
            continue
        if state.already_posted(key):
            send("That video was already posted. Skipped.")
            continue
        if not original.get("caption", "").startswith("#ad"):
            send("Not posted: this copy has no #ad caption. Reply to the captioned video.")
            continue
        if yaml.safe_load(Path("config.yaml").read_text())["app"].get("dry_run", True):
            send("Approved. Test mode is ON, so nothing was posted.")
            continue
        try:
            guard("publish_reel")
            media_id = post_reel(_download(original["video"]["file_id"]), original.get("caption", ""))
            state.record(key, media_id, original["caption"])
            log.info("reel published: %s", media_id)
            send("Posted to Instagram.")
        except Exception as e:  # noqa: BLE001 - tell the owner, continue with others
            log.error("publish failed: %s", type(e).__name__)
            send(f"Posting FAILED ({type(e).__name__}). Reply YES to the video again to retry.")


if __name__ == "__main__":
    init_db()
    check_replies()
