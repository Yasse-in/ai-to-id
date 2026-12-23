"""Logging configuration (rotating file + optional console)."""
from __future__ import annotations

import logging
import logging.handlers
import sys

from . import paths

_CONFIGURED = False


def setup_logging(level: str = "INFO") -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger()
    if _CONFIGURED:
        set_level(level)
        return logger
    logger.setLevel(logging.DEBUG)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    try:
        fh = logging.handlers.RotatingFileHandler(
            paths.logs_dir() / "ai-to-id.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
        )
        fh.setFormatter(fmt)
        fh.setLevel(logging.DEBUG)
        logger.addHandler(fh)
    except OSError:
        pass

    if sys.stderr is not None:  # pythonw has no console
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        sh.setLevel(logging.INFO)
        logger.addHandler(sh)

    _CONFIGURED = True
    set_level(level)
    return logger


def set_level(level: str) -> None:
    lvl = getattr(logging, str(level).upper(), logging.INFO)
    for h in logging.getLogger().handlers:
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
            h.setLevel(lvl)
        if isinstance(h, logging.FileHandler):
            h.setLevel(logging.DEBUG)
