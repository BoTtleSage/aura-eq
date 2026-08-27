"""File logging and crash capture.

A windowed build has no console: ``sys.stdout`` and ``sys.stderr`` are
None, so anything written there is lost and an unhandled exception dies
silently.  Everything is routed to ``%APPDATA%\\AuraEQ\\aura.log`` instead,
including Qt's own messages and any exception that escapes.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback
from pathlib import Path

from .config import CONFIG_DIR

LOG_FILE = CONFIG_DIR / "aura.log"

_installed = False


def setup(verbose: bool = False) -> logging.Logger:
    global _installed
    logger = logging.getLogger("aura")
    if _installed:
        return logger

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)

    handler = logging.handlers.RotatingFileHandler(
        LOG_FILE, maxBytes=512_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s  %(levelname)-7s  %(name)s: %(message)s")
    )
    logger.addHandler(handler)

    # A console is only there in a dev run; in a windowed build these are None.
    if sys.stderr is not None:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(logging.Formatter("%(levelname)-7s %(message)s"))
        logger.addHandler(stream)

    _install_excepthook(logger)
    _install_qt_handler(logger)
    _installed = True
    return logger


def _install_excepthook(logger: logging.Logger) -> None:
    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logger.critical(
            "unhandled exception\n%s",
            "".join(traceback.format_exception(exc_type, exc, tb)),
        )

    sys.excepthook = hook


def _install_qt_handler(logger: logging.Logger) -> None:
    """Send Qt's own warnings to the log rather than a dead stderr."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except ImportError:
        return

    levels = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def handler(mode, context, message) -> None:
        logging.getLogger("aura.qt").log(levels.get(mode, logging.INFO), message)

    qInstallMessageHandler(handler)
