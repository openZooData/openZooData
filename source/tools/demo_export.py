#!/usr/bin/env python3
"""
tools/demo_export.py — die Inhalte eines Zoos als Demo-Paket speichern.

    python3 tools/demo_export.py --zoo zoo_test1 --media-dir <pfad> --out <datei.zip>

Die Datenbank (PG_*) wird nur gelesen. Das Paket enthält keine Benutzer,
Tokens oder Feedback-Meldungen. Es gehört nicht in ein öffentliches Repository.
"""

import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

import psycopg2.extras  # noqa: E402

from db import get_pg_connection  # noqa: E402
from storage import STORAGE_DIR  # noqa: E402

# Tabelle → Auswahl. Die Reihenfolge ist die Ladereihenfolge in demo_load.py.
# %(zoo)s = Zoo-ID; %(species)s usw. = vorher ermittelte IDs.
TABLES = (
    ("zoos", "id = %(zoo)s"),
    ("taxonomy", "wikidata_id = ANY(%(taxonomy)s)"),
    ("species", "id = ANY(%(species)s)"),
    ("species_texts", "species_id = ANY(%(species)s)"),
    ("domains", "zoo_id = %(zoo)s"),
    ("media", "zoo_id = %(zoo)s OR (entity_type = 'species' AND entity_id = ANY(%(species)s))"
              " OR id = ANY(%(media)s)"),
    ("houses", "zoo_id = %(zoo)s"),
    ("enclosures", "zoo_id = %(zoo)s"),
    ("locations", "zoo_id = %(zoo)s"),
    ("location_species", "location_id = ANY(%(locations)s) AND species_id = ANY(%(species)s)"),
    ("enclosure_species", "zoo_id = %(zoo)s"),
    ("feeding_times", "enclosure_species_id = ANY(%(entries)s)"),
    ("births", "zoo_id = %(zoo)s"),
    ("geo_points", "(entity_type = 'zoo' AND entity_id = %(zoo)s)"
                   " OR (entity_type = 'enclosure' AND entity_id = ANY(%(enclosures)s))"
                   " OR (entity_type = 'enclosure_species' AND entity_id = ANY(%(entries)s))"
                   " OR (entity_type = 'house' AND entity_id = ANY(%(houses)s))"
                   " OR (entity_type = 'location' AND entity_id = ANY(%(locations)s))"),
    ("zoo_opening_hours", "zoo_id = %(zoo)s"),
    ("house_opening_hours", "house_id = ANY(%(houses)s)"),
    ("opening_hours", "location_id = ANY(%(locations)s)"),
    ("translations", "(entity_type = 'species' AND entity_id = ANY(%(species)s))"
                     " OR (entity_type = 'location' AND entity_id = ANY(%(locations)s))"),
)
# Felder, die Personen nennen können oder aus Rückmeldungen stammen.
CLEARED = {
    "zoos": {"email": None, "media_hash": None},
    "media": {"uploaded_by": None},
    "species_texts": {"helpful_count": 0, "excellent_count": 0},
}


def ids(cur, sql: str, params: dict) -> list[int]:
    cur.execute(sql, params)
    return sorted({row["id"] for row in cur.fetchall() if row["id"] is not None})


def collect(cur, slug: str) -> dict:
    cur.execute("SELECT id FROM zoo.zoos WHERE slug = %s", (slug,))
    row = cur.fetchone()
    if not row:
        raise SystemExit(f"FEHLER: Zoo {slug} nicht gefunden")
    params = {"zoo": row["id"]}
    for key, table in (("houses", "houses"), ("enclosures", "enclosures"),
                       ("locations", "locations"), ("entries", "enclosure_species")):
        params[key] = ids(cur, f"SELECT id FROM zoo.{table} WHERE zoo_id = %(zoo)s", params)
    params["species"] = ids(cur, """
        SELECT species_id AS id FROM zoo.enclosure_species WHERE zoo_id = %(zoo)s
        UNION SELECT species_id FROM zoo.births WHERE zoo_id = %(zoo)s
        UNION SELECT species_id FROM zoo.location_species WHERE location_id = ANY(%(locations)s)
        UNION SELECT species_id FROM zoo.feeding_times WHERE enclosure_species_id = ANY(%(entries)s)
    """, params)
    # Arten verweisen über die Wikidata-Kennung auf die Taxonomie.
    ranks = ("kingdom", "phylum", "class", "order", "family", "genus")
    params["taxonomy"] = ids(cur, " UNION ".join(
        f"SELECT tax_{rank}_id AS id FROM zoo.species WHERE id = ANY(%(species)s)" for rank in ranks), params)
    # Bilder, auf die verwiesen wird, auch wenn sie zu keinem oder einem anderen Zoo gehören.
    cur.execute("""
        SELECT to_jsonb(t) AS data FROM zoo.zoos t WHERE id = %(zoo)s
        UNION ALL SELECT to_jsonb(t) FROM zoo.species t WHERE id = ANY(%(species)s)
        UNION ALL SELECT to_jsonb(t) FROM zoo.domains t WHERE zoo_id = %(zoo)s
        UNION ALL SELECT to_jsonb(t) FROM zoo.houses t WHERE zoo_id = %(zoo)s
        UNION ALL SELECT to_jsonb(t) FROM zoo.enclosures t WHERE zoo_id = %(zoo)s
        UNION ALL SELECT to_jsonb(t) FROM zoo.locations t WHERE zoo_id = %(zoo)s
        UNION ALL SELECT to_jsonb(t) FROM zoo.enclosure_species t WHERE zoo_id = %(zoo)s
    """, params)
    params["media"] = sorted({
        value for row in cur.fetchall() for column, value in row["data"].items()
        if value is not None and ("media_id" in column or column.startswith("map_overlay_"))
        and column.endswith("_id")
    })

    tables = {}
    for table, condition in TABLES:
        cur.execute(f"SELECT to_jsonb(t) AS data FROM zoo.{table} t WHERE {condition}", params)
        tables[table] = [{**row["data"], **CLEARED.get(table, {})} for row in cur.fetchall()]
    for media in tables["media"]:
        if media["zoo_id"] != params["zoo"]:
            media["zoo_id"] = None
    return tables


def clear_foreign_references(tables: dict) -> list[str]:
    """
    Verweise auf Bereiche, Häuser oder Gehege eines anderen Zoos kommen in
    gewachsenen Daten vor. Im Paket werden sie geleert und gemeldet.
    """
    present = {column: {row["id"] for row in tables[table]} for column, table in
               (("domain_id", "domains"), ("house_id", "houses"), ("enclosure_id", "enclosures"))}
    cleared = []
    for table in ("houses", "enclosures", "locations", "enclosure_species"):
        for row in tables[table]:
            for column, known in present.items():
                if row.get(column) is not None and row[column] not in known:
                    cleared.append(f"{table} {row['id']}: {column} {row[column]}")
                    row[column] = None
    return cleared


def media_path(media_dir: Path, media: dict) -> str | None:
    """Relativer Pfad der Datei; storage_path ist mal Verzeichnis, mal Datei."""
    base = media_dir.resolve()
    for relative in (f"{media['storage_path'].rstrip('/')}/{media['filename']}", media["storage_path"]):
        path = (base / relative).resolve()
        if path.is_file() and path.is_relative_to(base):
            return path.relative_to(base).as_posix()
    return None


def export(slug: str, media_dir: Path, out: Path) -> tuple[dict, list[str], list[str]]:
    conn = get_pg_connection()
    try:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            tables = collect(cur, slug)
    finally:
        conn.close()

    cleared = clear_foreign_references(tables)
    missing = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("data.json", json.dumps({"zoo": slug, "tables": tables}, ensure_ascii=False))
        added = set()
        for media in tables["media"]:
            relative = media_path(media_dir, media)
            if relative is None:
                missing.append(f"{media['entity_type']}: {media['filename']}")
            elif relative not in added:
                archive.write(media_dir / relative, f"media/{relative}")
                added.add(relative)
    return tables, missing, cleared


def main() -> int:
    parser = argparse.ArgumentParser(description="Demo-Paket eines Zoos erzeugen")
    parser.add_argument("--zoo", default="zoo_test1")
    parser.add_argument("--media-dir", default=STORAGE_DIR)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out).resolve()
    repository = Path(__file__).resolve().parent.parent.parent
    if (repository / ".git").exists() and out.is_relative_to(repository):
        print("FEHLER: Das Paket darf nicht innerhalb des Repositorys liegen", file=sys.stderr)
        return 1
    tables, missing, cleared = export(args.zoo, Path(args.media_dir), out)
    print(f"{out}: {len(tables['species'])} Arten, {len(tables['enclosure_species'])} Tiereinträge, "
          f"{len(tables['media'])} Medieneinträge")
    if cleared:
        print(f"{len(cleared)} Verweise auf einen anderen Zoo wurden im Paket geleert:")
        for line in cleared:
            print(f"  {line}")
    if missing:
        print(f"{len(missing)} Mediendateien fehlen:")
        for line in missing:
            print(f"  {line}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
