#!/usr/bin/env python3
"""
tools/restore.py <Name> — eine Sicherung in eine leere Installation zurückspielen.

Vorher app und scheduler anhalten. Ohne Namen werden die Sicherungen gelistet.
Eine Installation, die schon Zoos enthält, wird nicht überschrieben.
"""

import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import backup  # noqa: E402  (lädt auch die .env)
from db import get_pg_connection  # noqa: E402


def installation_has_zoos() -> bool:
    conn = get_pg_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('zoo.zoos') IS NOT NULL")
            if not cur.fetchone()[0]:
                return False
            cur.execute("SELECT EXISTS (SELECT 1 FROM zoo.zoos)")
            return cur.fetchone()[0]
    finally:
        conn.close()


def restore(source: Path) -> None:
    for name, prefix in backup.DATABASES.items():
        args, env, database = backup.connection_args(prefix)
        subprocess.run(["pg_restore", *args, "-d", database, "--clean", "--if-exists",
                        "--no-owner", "--no-privileges", "--single-transaction",
                        "--exit-on-error", str(source / f"{name}.dump")], env=env, check=True)
    for name, directory in backup.ARCHIVES.items():
        Path(directory).mkdir(parents=True, exist_ok=True)
        with tarfile.open(source / f"{name}.tar.gz") as archive:
            # Das Wurzelverzeichnis selbst gehört oft zu einem Volume.
            members = [m for m in archive.getmembers() if m.name != "."]
            archive.extractall(directory, members=members, filter="data")


def main() -> int:
    if len(sys.argv) != 2:
        print("Aufruf: restore.py <Name>. Vorhandene Sicherungen:")
        for path in backup.backups():
            print(f"  {path.name}")
        return 2
    source = backup.backup_root() / sys.argv[1]
    if not backup.NAME_PATTERN.match(sys.argv[1]) or not source.is_dir():
        print(f"FEHLER: Sicherung {sys.argv[1]} nicht gefunden", file=sys.stderr)
        return 1
    if installation_has_zoos():
        print("FEHLER: Die Installation enthält bereits Zoos und wird nicht überschrieben",
              file=sys.stderr)
        return 1
    restore(source)
    print(f"Wiederhergestellt aus {source.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
