"""csvault operator CLI: init DB, healthcheck, kill switch control."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import settings
from app.core.db import init_db, log_event
from app.core.kill import halt, is_halted, resume


def cmd_init(_args: argparse.Namespace) -> None:
    init_db()
    print(f"DB ready at {settings.db_path}")


def cmd_health(_args: argparse.Namespace) -> None:
    init_db()
    checks = {
        "db": True,
        "killswitch": not is_halted(),
        "ig_user_id": bool(settings.instagram.ig_user_id),
        "ig_token": bool(settings.instagram.token),
        "telegram": bool(settings.telegram.bot_token and settings.telegram.chat_id),
        "affiliate_link": settings.placeholders.get("affiliate_link") not in ("", "REPLACE_WITH_AFFILIATE_LINK"),
        "llm_api_key": bool(settings.llm.api_key),
        "s3": bool(settings.s3.access_key_id and settings.s3.secret_access_key),
    }
    width = max(len(k) for k in checks)
    for k, v in checks.items():
        print(f"  {k:<{width}}  {'OK' if v else 'MISSING'}")
    missing = [k for k, v in checks.items() if not v and k != "killswitch"]
    if missing:
        print("\nFill .env for: " + ", ".join(missing))
        sys.exit(1)


def cmd_kill(args: argparse.Namespace) -> None:
    if args.on_off == "on":
        halt(reason=args.reason or "cli")
        print("kill switch: ON (all jobs blocked)")
    else:
        resume()
        print("kill switch: OFF")


def main() -> None:
    p = argparse.ArgumentParser(prog="csvault")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create SQLite schema")
    sub.add_parser("health", help="show config/secrets readiness")
    k = sub.add_parser("kill", help="kill switch on/off")
    k.add_argument("on_off", choices=["on", "off"])
    k.add_argument("--reason", default="")
    a = p.parse_args()
    {"init": cmd_init, "health": cmd_health, "kill": cmd_kill}[a.cmd](a)


if __name__ == "__main__":
    main()
