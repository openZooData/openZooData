#!/usr/bin/env python3
"""
tools/migrate.py — versionierter Aufbau der Zoo- und Auth-Datenbank.

    python3 tools/migrate.py              # ausstehende Schritte anwenden
    python3 tools/migrate.py status       # angewendete und ausstehende Schritte
    python3 tools/migrate.py adopt        # bestehende Datenbank übernehmen
    python3 tools/migrate.py manifest     # Struktur des Ausgangsstands festhalten

Migrationen liegen als NNNN_name.sql unter source/migrations/<zoo|auth>/.
Jeder Schritt läuft in einer Transaktion zusammen mit seinem Vermerk.
Die Verbindungen kommen aus PG_* und AUTH_* (siehe db.py).
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

SOURCE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SOURCE_DIR))

from helpers.env_loader import load_env  # noqa: E402

load_env()

import psycopg2  # noqa: E402

from db import get_auth_connection, get_pg_connection  # noqa: E402

DATABASES = {"zoo": get_pg_connection, "auth": get_auth_connection}
# Bis zu dieser Version gehört alles zum Ausgangsstand (Struktur und Stammdaten).
BASELINE_VERSION = 2
LOCK_ID = 7_420_001
FILE_PATTERN = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class MigrationError(Exception):
    pass


def migrations_dir() -> Path:
    return Path(os.environ.get("MIGRATIONS_DIR") or SOURCE_DIR / "migrations")


def load_migrations(db: str) -> list[tuple[int, Path]]:
    found = {}
    for path in sorted((migrations_dir() / db).glob("*.sql")):
        match = FILE_PATTERN.match(path.name)
        if not match:
            raise MigrationError(f"Ungültiger Dateiname: {path.name}")
        version = int(match.group(1))
        if version in found:
            raise MigrationError(f"Version {version} doppelt vergeben ({db})")
        found[version] = path
    return sorted(found.items())


def connect(db: str):
    """Wartet bis DB_WAIT_SECONDS auf den Datenbankserver."""
    deadline = time.monotonic() + int(os.environ.get("DB_WAIT_SECONDS", "60"))
    os.environ.setdefault("PGCONNECT_TIMEOUT", "5")
    while True:
        try:
            return DATABASES[db]()
        except psycopg2.OperationalError as exc:
            if time.monotonic() >= deadline:
                raise MigrationError(
                    f"{db}-Datenbank nicht erreichbar: {str(exc).strip()}"
                ) from exc
            time.sleep(2)


def has_version_table(cur) -> bool:
    cur.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL")
    return cur.fetchone()[0]


def has_tables(cur) -> bool:
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM pg_tables
            WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
              AND tablename <> 'schema_migrations'
        )
    """)
    return cur.fetchone()[0]


def applied_versions(cur) -> set[int]:
    if not has_version_table(cur):
        return set()
    cur.execute("SELECT version FROM public.schema_migrations")
    return {row[0] for row in cur.fetchall()}


def create_version_table(cur) -> None:
    cur.execute("""
        CREATE TABLE IF NOT EXISTS public.schema_migrations (
            version    integer PRIMARY KEY,
            name       text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def record(cur, version: int, path: Path) -> None:
    cur.execute(
        "INSERT INTO public.schema_migrations (version, name) VALUES (%s, %s)",
        (version, path.name),
    )


def migrate(db: str) -> None:
    conn = connect(db)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
            if not has_version_table(cur):
                if has_tables(cur):
                    raise MigrationError(
                        f"{db}-Datenbank enthält Tabellen ohne Versionsvermerk und "
                        "wird nicht verändert. Bestehende Installation übernehmen mit: "
                        "python3 tools/migrate.py adopt"
                    )
                create_version_table(cur)
        with conn, conn.cursor() as cur:
            done = applied_versions(cur)
        pending = [(v, p) for v, p in load_migrations(db) if v not in done]
        for version, path in pending:
            try:
                with conn, conn.cursor() as cur:
                    cur.execute("SET LOCAL search_path = public")
                    cur.execute(path.read_text(encoding="utf-8"))
                    record(cur, version, path)
            except psycopg2.Error as exc:
                raise MigrationError(
                    f"{db}: {path.name} fehlgeschlagen und zurückgerollt: "
                    f"{str(exc).strip()}"
                ) from exc
            print(f"{db}: {path.name} angewendet")
        if not pending:
            print(f"{db}: aktuell")
    finally:
        conn.close()


def structure(cur) -> list[str]:
    """Vergleichbare Beschreibung von Spalten, Constraints und Indizes."""
    cur.execute("SET LOCAL search_path = pg_catalog")
    cur.execute("""
        SELECT format('Spalte %s.%s.%s %s%s%s', n.nspname, c.relname, a.attname,
                      format_type(a.atttypid, a.atttypmod),
                      CASE WHEN a.attnotnull THEN ' NOT NULL' ELSE '' END,
                      COALESCE(' DEFAULT ' || pg_get_expr(d.adbin, d.adrelid), ''))
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid AND c.relkind IN ('r', 'p')
        JOIN pg_namespace n ON n.oid = c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        WHERE a.attnum > 0 AND NOT a.attisdropped
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
          AND c.relname <> 'schema_migrations'
        UNION ALL
        SELECT format('Constraint %s.%s.%s %s', n.nspname, c.relname, k.conname,
                      pg_get_constraintdef(k.oid))
        FROM pg_constraint k
        JOIN pg_class c ON c.oid = k.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE k.contype <> 'n'
          AND n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND c.relname <> 'schema_migrations'
        UNION ALL
        SELECT format('Index %s', indexdef)
        FROM pg_indexes
        WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
          AND tablename <> 'schema_migrations'
    """)
    return sorted(row[0] for row in cur.fetchall())


def manifest(db: str) -> None:
    conn = connect(db)
    try:
        with conn, conn.cursor() as cur:
            lines = structure(cur)
    finally:
        conn.close()
    target = migrations_dir() / db / "structure.json"
    target.write_text(json.dumps(lines, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{db}: {len(lines)} Einträge in {target}")


def normalize(line: str) -> str:
    """
    PostgreSQL gibt dieselbe CHECK-Regel je nach Entstehung verschieden aus,
    z. B. ARRAY[('a'::character varying)::text] gegenüber
    (ARRAY['a'::character varying])::text[]. Nur diese Unterschiede entfernen.
    """
    if not line.startswith("Constraint ") or "ARRAY[" not in line:
        return line
    line = re.sub(r"::(?:character varying|text)(?:\[\])?", "", line)
    line = re.sub(r"\(('[^']*')\)", r"\1", line)
    count = 1
    while count:
        line, count = re.subn(r"\((ARRAY\[[^\]]*\])\)", r"\1", line)
    return line


def check_adoptable(db: str, conn) -> None:
    stored = json.loads((migrations_dir() / db / "structure.json").read_text(encoding="utf-8"))
    expected = {normalize(line) for line in stored}
    with conn, conn.cursor() as cur:
        if has_version_table(cur):
            raise MigrationError(f"{db}-Datenbank hat bereits einen Versionsvermerk")
        actual = {normalize(line) for line in structure(cur)}
    differences = [f"  fehlt: {line}" for line in sorted(expected - actual)]
    differences += [f"  zusätzlich: {line}" for line in sorted(actual - expected)]
    if differences:
        raise MigrationError(
            f"{db}-Datenbank passt nicht zum Ausgangsstand:\n" + "\n".join(differences)
        )


def adopt() -> None:
    """Erst beide Datenbanken prüfen, dann beide vermerken."""
    connections = {}
    try:
        for db in DATABASES:
            connections[db] = connect(db)
        problems = []
        for db, conn in connections.items():
            try:
                check_adoptable(db, conn)
            except MigrationError as exc:
                problems.append(str(exc))
        if problems:
            raise MigrationError("\n".join(problems))
        for db, conn in connections.items():
            with conn, conn.cursor() as cur:
                create_version_table(cur)
                for version, path in load_migrations(db):
                    if version <= BASELINE_VERSION:
                        record(cur, version, path)
            print(f"{db}: als Ausgangsstand vermerkt")
    finally:
        for conn in connections.values():
            conn.close()


def status() -> None:
    for db in DATABASES:
        conn = connect(db)
        try:
            with conn, conn.cursor() as cur:
                done = applied_versions(cur)
        finally:
            conn.close()
        for version, path in load_migrations(db):
            print(f"{db}: {path.name}: {'angewendet' if version in done else 'ausstehend'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Datenbank-Migrationen")
    parser.add_argument("command", nargs="?", default="migrate",
                        choices=["migrate", "status", "adopt", "manifest"])
    command = parser.parse_args().command
    try:
        if command == "adopt":
            adopt()
        elif command == "status":
            status()
        else:
            for db in DATABASES:
                (migrate if command == "migrate" else manifest)(db)
    except MigrationError as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
