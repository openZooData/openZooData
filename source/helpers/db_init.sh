#!/usr/bin/env bash
# Richtet beide Datenbanken ein oder aktualisiert sie (siehe tools/migrate.py).
# Die Zugangsdaten kommen aus der Umgebung oder der .env-Datei.
set -euo pipefail

SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

exec python3 "$SOURCE_DIR/tools/migrate.py" "$@"
