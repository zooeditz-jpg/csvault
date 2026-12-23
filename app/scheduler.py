"""Job runner: APScheduler process that hosts all cron jobs.

Phase 0 registers exactly one job: refresh_instagram_token (daily 04:00).
Later phases register their own jobs here via register_jobs().
Every job body starts with kill.guard(job_name) so the kill switch wins.
"""
from __future__ import annotations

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

        import datetime as dt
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
    
    video = render(draft)
    send_video(video)
    from app.core.publish import approve_and_publish
    approve_and_publish(video, draft["caption"])
    """Write one script and send it to Telegram for review."""
    guard("send_draft")
    from app.core.script import write_script
    from app.core.telegram import send
    draft = write_script()
    from app.core.render import render, send_video
    send_video(render(draft))
    log.info("video sent to Telegram")

def run_once() -> None:
    """Run every registered job exactly once, then exit.

    Used by CI / GitHub Actions, where a long-lived blocking scheduler
    makes no sense (a job that never ends burns runner minutes).
    """
    for fn in (refresh_instagram_token, send_draft):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - log and continue with next job
            log.error("run_once: %s failed: %s", fn.__name__, e)


def main() -> None:
    import sys
    if "--once" in sys.argv:
        init_db()
        log_event("scheduler.run_once", {})
        log.info("single-pass mode: running all jobs once")
        run_once()
        return
    init_db()
    log_event("scheduler.start", {"timezone": settings.app.timezone})
    log.info("csvault scheduler starting; killswitch=%s", "ON" if is_halted() else "off")
    sched = build_scheduler()
    try:
        sched.start()
    except (KeyboardInterrupt, SystemExit):
        log_event("scheduler.stop", {})
        log.info("scheduler stopped")


if __name__ == "__main__":
    main()
