"""Log file always logging in background to trace crashes
"""

import logging
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_NAME = "tasksloth.log"
MAX_BYTES = 256 * 1024
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

log = logging.getLogger("tasksloth")
_path: Path | None = None


def setup(directory: Path, version: str, platform: str = "") -> Path:
    """Log setup"""
    global _path
    path = Path(directory) / LOG_NAME
    root = logging.getLogger()
    if _path != path:
        for handler in [h for h in root.handlers if getattr(h, "tasksloth", False)]:
            root.removeHandler(handler)
            handler.close()
        handler = RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter(FORMAT))
        handler.setLevel(logging.INFO)
        handler.tasksloth = True
        root.addHandler(handler)
        # External events min report level: warning
        # App events min report level: info
        if root.level == logging.NOTSET or root.level > logging.WARNING:
            root.setLevel(logging.WARNING)
        log.setLevel(logging.INFO)
        _catch_uncaught()
        _path = path
    log.info("Tasksloth %s starting%s (Python %s)", version, f" on {platform}" if platform else "", sys.version.split()[0])
    return path


def _catch_uncaught() -> None:
    previous, previous_thread = sys.excepthook, threading.excepthook

    def on_main(kind, value, traceback):
        log.critical("Uncaught error", exc_info=(kind, value, traceback))
        previous(kind, value, traceback)

    def on_thread(args):
        log.critical("Uncaught error in a background thread", exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        previous_thread(args)

    if getattr(sys.excepthook, "tasksloth", False):
        return
    on_main.tasksloth = True
    sys.excepthook = on_main
    threading.excepthook = on_thread


def recent(max_chars: int = 20_000) -> str:
    """End of log for easy copying"""
    if _path is None:
        return ""
    for handler in logging.getLogger().handlers:
        if getattr(handler, "tasksloth", False):
            handler.flush()
    text = ""
    for part in (_path.with_name(LOG_NAME + ".1"), _path):
        if part.exists():
            text += part.read_text(encoding="utf-8", errors="replace")
    return text[-max_chars:]
