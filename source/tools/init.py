#!/usr/bin/env python3
"""
tools/init.py — läuft vor jedem Start der Container-Installation:
Konfiguration prüfen, Datenbanken aktualisieren, ersten Admin anlegen.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

from helpers import config_check  # noqa: E402

try:
    config_check.require()
except RuntimeError as exc:
    sys.exit(f"FEHLER: {exc}")

import create_admin  # noqa: E402
import migrate  # noqa: E402

try:
    for database in migrate.DATABASES:
        migrate.migrate(database)
except migrate.MigrationError as exc:
    sys.exit(f"FEHLER: {exc}")

sys.exit(create_admin.main())
