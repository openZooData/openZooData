"""Konfigurierbare Verzeichnisse (nach load_env() importieren)."""

import os
from pathlib import Path

# Veröffentlichte Zoo-Datenbanken und Medienpakete.
SQLITE_DIR = os.environ.get("SQLITE_DIR") or str(Path.home() / "sqlite")
