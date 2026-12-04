"""On-device preferences
"""

import json

from db import data_dir

PREFS_PATH = data_dir() / "ui_state.json"


def _load() -> dict:
    try:
        stored = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # Missing or corrupt failsafe
        return {}
    return stored if isinstance(stored, dict) else {}


def get(key: str, default=None):
    return _load().get(key, default)


def put(key: str, value) -> None:
    stored = _load()
    stored[key] = value
    try:
        PREFS_PATH.write_text(json.dumps(stored), encoding="utf-8")
    except OSError:
        pass  # failsafe for read-only data dir
