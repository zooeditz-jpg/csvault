"""Global kill switch.

HALT file present -> every scheduled job refuses to run. Set it with
`python scripts/cli.py kill on` or the Telegram /stop command (Phase 8).
"""
from __future__ import annotations

import pathlib

from app.core.config import settings
from app.core.db import log_event

# Two mechanisms, deliberately:
#  - a HALT file next to the DB (visible, survives process restarts within a boot)
#  - the meta table flag (durable across reboots and sandbox recycles)
HALT_FILE = settings.db_path.parent / "HALT"


def is_halted() -> bool:
    if HALT_FILE.exists():
        return True
    from app.core.db import get_meta
    return get_meta("killswitch", "off") == "on"


def halt(reason: str = "manual") -> None:
    HALT_FILE.parent.mkdir(parents=True, exist_ok=True)
    HALT_FILE.write_text(reason + "\n")
    from app.core.db import set_meta
    set_meta("killswitch", "on")
    log_event("killswitch.on", {"reason": reason})


def resume() -> None:
    HALT_FILE.unlink(missing_ok=True)
    from app.core.db import set_meta
    set_meta("killswitch", "off")
    log_event("killswitch.off", {})


def guard(job_name: str) -> None:
    """Call at the top of every scheduled job. Raises if halted."""
    if is_halted():
        log_event("job.blocked", {"job": job_name, "reason": "killswitch"})
        raise RuntimeError(f"kill switch active - {job_name} refused to run")
