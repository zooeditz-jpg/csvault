"""Job runner. `--once` runs every job one time (GitHub Actions)."""
from __future__ import annotations

import datetime as dt
import sys

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from app.core.config import settings
from app.core.db import init_db, log_event
from app.core.kill import guard, is_halted
from app.core.log import log


def refresh_instagram_token() -> str | None:
    """Daily: refresh the long-lived IG token if close to expiry."""
    guard("refresh_instagram_token")
    from app.core.instagram import InstagramClient
    client = InstagramClient()
    try:
        info = client.debug_token()
        if not info.valid:
            raise RuntimeError("IG token is invalid; generate a new one")
        if info.expires_at is None or info.expires_at.timestamp() == 0:
            log.info("IG token valid, no expiry reported; skipping refresh")
            return None
        hours_left = (info.expires_at - dt.datetime.now(dt.timezone.utc)).total_seconds() / 3600
        log.info("IG token valid, %.1f h left", hours_left)
        if hours_left < settings.instagram.token_refresh_margin_hours:
            new = client.refresh_long_lived_token()
            log.info("IG token refreshed (new length %d)", len(new or ""))
            return new
    except Exception as e:  # noqa: BLE001 - log + re-raise for scheduler
        log_event("token.refresh_failed", {"error": str(e)}, ok=False)
        log.error("token refresh failed: %s", e)
        raise
    return None


def send_draft() -> None:
    """Write a script, make the video, ask for approval, publish."""
    guard("send_draft")
    from app.core.publish import approve_and_publish
    from app.core.render import render, send_video
    from app.core.script import write_script
    from app.core.telegram import send

    draft = write_script()
    send("NEW DRAFT (not posted)\n\n" + draft["caption"])
    video = render(draft)
    send_video(video)
    log.info("video sent to Telegram")
    approve_and_publish(video, draft["caption"])


def run_once() -> None:
    """Run every job exactly once, then exit."""
    for fn in (refresh_instagram_token, send_draft):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - log and continue with next job
            log.error("run_once: %s failed: %s", fn.__name__, e)


def build_scheduler() -> BlockingScheduler:
    sched = BlockingScheduler(timezone=settings.app.timezone)
    sched.add_job(refresh_instagram_token, CronTrigger.from_crontab(
        settings.instagram.token_refresh_cron, timezone=settings.app.timezone))
    return sched


def main() -> None:
    init_db()
    if "--once" in sys.argv:
        log_event("scheduler.run_once", {})
        log.info("single-pass mode: running all jobs once")
        run_once()
        return
    log_event("scheduler.start", {"timezone": settings.app.timezone})
    log.info("csvault scheduler starting; killswitch=%s", "ON" if is_halted() else "off")
    try:
        build_scheduler().start()
    except (KeyboardInterrupt, SystemExit):
        log_event("scheduler.stop", {})
        log.info("scheduler stopped")


if __name__ == "__main__":
    main()
