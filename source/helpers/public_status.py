"""
helpers/public_status.py — Stand der Übertragung auf die öffentliche Ablage.

Liegt neben den veröffentlichten Dateien, damit Scheduler und
Konfigurationsseite ihn lesen können. Enthält keine Zugangsdaten.
"""

import json
import os
from pathlib import Path

from helpers.paths import SQLITE_DIR

SETTINGS = ("PUBLIC_DELIVERY_URL", "PUBLISH_SFTP_HOST", "PUBLISH_SFTP_USER",
            "PUBLISH_SFTP_PASSWORD", "PUBLISH_SFTP_HOSTKEY")


def enabled() -> bool:
    """Ob überhaupt eine Ablage eingerichtet werden sollte."""
    return bool(os.getenv("PUBLISH_SFTP_HOST"))


def missing_settings() -> list:
    return [name for name in SETTINGS if not os.getenv(name)]


def state_path() -> Path:
    return Path(SQLITE_DIR) / ".public-upload.json"


def read() -> dict:
    try:
        return json.loads(state_path().read_text())
    except (OSError, ValueError):
        return {}


def write(state: dict) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(state, indent=2))
    os.replace(partial, path)
