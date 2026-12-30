#!/usr/bin/env python3
"""
tools/demo_load.py <paket.zip> — ein Demo-Paket in eine leere Installation laden.

Es wird nichts geladen, wenn schon Zoos oder Arten vorhanden sind.
"""

import json
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import demo_export  # noqa: E402  (lädt auch die .env)

from helpers import weekdays  # noqa: E402
from db import get_pg_connection  # noqa: E402
from storage import STORAGE_DIR  # noqa: E402

TABLE_NAMES = [table for table, _ in demo_export.TABLES]


def is_deferred(table: str, column: str) -> bool:
    """Verweise auf Medien bilden Kreise und werden erst zuletzt gesetzt."""
    return table in ("zoos", "species", "houses", "enclosures", "locations") and column.endswith("_id") \
        and ("media_id" in column or column.startswith("map_overlay_"))


def insert(cur, tables: dict) -> None:
    deferred = []
    for table in TABLE_NAMES:
        for row in tables.get(table, []):
            later = {c: v for c, v in row.items() if v is not None and is_deferred(table, c)}
            if later:
                deferred.append((table, row["id"], later))
            row = {**row, **{c: None for c in later}}
            # Ältere Pakete enthalten Wochentage als Namen.
            if table.endswith("opening_hours") and isinstance(row.get("day_of_week"), str):
                row["day_of_week"] = weekdays.parse(row["day_of_week"])
            cur.execute(f"INSERT INTO zoo.{table} SELECT * FROM jsonb_populate_record(NULL::zoo.{table}, %s)",
                        (json.dumps(row),))
    for table, row_id, values in deferred:
        # Spaltennamen stammen aus dem Paket und werden deshalb gegen die Tabelle geprüft.
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'zoo' AND table_name = %s", (table,))
        known = {r[0] for r in cur.fetchall()}
        columns = [c for c in values if c in known]
        cur.execute(f"UPDATE zoo.{table} SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s",
                    [values[c] for c in columns] + [row_id])
    # Die IDs wurden übernommen; die Zähler müssen dahinter weiterlaufen.
    for table in TABLE_NAMES:
        cur.execute("""
            SELECT pg_get_serial_sequence(%s, 'id') FROM information_schema.columns
            WHERE table_schema = 'zoo' AND table_name = %s AND column_name = 'id'
        """, (f"zoo.{table}", table))
        row = cur.fetchone()
        if row and row[0]:
            cur.execute(f"SELECT setval(%s, max(id)) FROM zoo.{table} HAVING max(id) IS NOT NULL", (row[0],))


def copy_media(archive: zipfile.ZipFile, target: Path) -> int:
    base = target.resolve()
    count = 0
    for name in archive.namelist():
        if not name.startswith("media/") or name.endswith("/"):
            continue
        path = (base / name.removeprefix("media/")).resolve()
        if not path.is_relative_to(base):
            raise ValueError(f"Unzulässiger Pfad im Paket: {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(name) as source, path.open("wb") as destination:
            shutil.copyfileobj(source, destination)
        count += 1
    return count


def main() -> int:
    if len(sys.argv) != 2:
        print("Aufruf: demo_load.py <paket.zip>")
        return 2
    with zipfile.ZipFile(sys.argv[1]) as archive:
        package = json.loads(archive.read("data.json"))
        conn = get_pg_connection()
        try:
            with conn, conn.cursor() as cur:
                cur.execute("LOCK TABLE zoo.zoos IN EXCLUSIVE MODE")
                cur.execute("SELECT EXISTS (SELECT 1 FROM zoo.zoos) OR EXISTS (SELECT 1 FROM zoo.species)")
                if cur.fetchone()[0]:
                    print("FEHLER: Die Installation enthält bereits Zoos oder Arten; nichts geladen",
                          file=sys.stderr)
                    return 1
                insert(cur, package["tables"])
                files = copy_media(archive, Path(STORAGE_DIR))
        finally:
            conn.close()
    print(f"Zoo {package['zoo']} geladen ({files} Mediendateien). Jetzt veröffentlichen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
