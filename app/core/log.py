"""Console + rotating-file logging. Files under logs/ (gitignored)."""
from __future__ import annotations

import logging
import logging.handlers
import pathlib
import sys

from app.core.config import ROOT

LOG_DIR = ROOT / "logs"
_fmt = logging.Formatter(
    "%(asctime)s %(levelname)-7s %(name)s: %(message)s")


def get_logger(name: str) -> logging.Logger:
    lg = logging.getLogger(name)
    if lg.handlers:
        return lg
    lg.setLevel(logging.INFO)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(_fmt)
    lg.addHandler(sh)
    LOG_DIR.mkdir(exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(
        LOG_DIR / "csvault.log", maxBytes=2_000_000, backupCount=3)
    fh.setFormatter(_fmt)
    lg.addHandler(fh)
    lg.propagate = False
    return lg


log = get_logger("csvault")
