#!/usr/bin/env python3
"""
tools/backup.py — Sicherung beider Datenbanken, der Medien und der
veröffentlichten Dateien nach BACKUP_DIR/<Zeitstempel>/.

BACKUP_KEEP (Vorgabe 14) begrenzt die Zahl der aufbewahrten Sicherungen.
"""

import os
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

from helpers.paths import SQLITE_DIR  # noqa: E402
from storage import STORAGE_DIR  # noqa: E402

NAME_PATTERN = re.compile(r"^\d{8}-\d{6}(-\d+)?$")
DATABASES = {"zoo": "PG", "auth": "AUTH"}
ARCHIVES = {"media": STORAGE_DIR, "sqlite": SQLITE_DIR}


def backup_root() -> Path:
    return Path(os.environ.get("BACKUP_DIR") or Path.home() / "backup")


def connection_args(prefix: str):
    """Argumente und Umgebung für pg_dump/pg_restore (PG_* bzw. AUTH_*)."""
    env = {**os.environ, "PGPASSWORD": os.environ[f"{prefix}_PASSWORD"]}
    args = ["-h", os.environ[f"{prefix}_HOST"], "-p", os.environ.get(f"{prefix}_PORT") or "5432",
            "-U", os.environ[f"{prefix}_USER"]]
    return args, env, os.environ[f"{prefix}_NAME"]


def backups() -> list[Path]:
    root = backup_root()
    if not root.is_dir():
        return []
    return sorted(p for p in root.iterdir() if p.is_dir() and NAME_PATTERN.match(p.name))


def newest_backup() -> Path | None:
    found = backups()
    return found[-1] if found else None


def create() -> Path:
    root = backup_root()
    root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target, counter = root / stamp, 1
    while target.exists():
        counter += 1
        target = root / f"{stamp}-{counter}"
    partial = root / f".{target.name}.partial"
    partial.mkdir()
    try:
        for name, prefix in DATABASES.items():
            args, env, database = connection_args(prefix)
            subprocess.run(["pg_dump", *args, "-Fc", "--no-owner", "--no-privileges",
                            "-f", str(partial / f"{name}.dump"), database], env=env, check=True)
        for name, directory in ARCHIVES.items():
            with tarfile.open(partial / f"{name}.tar.gz", "w:gz") as archive:
                if Path(directory).is_dir():
                    archive.add(directory, arcname=".")
        partial.rename(target)
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return target


def prune(keep: int) -> None:
    for old in backups()[:-keep] if keep > 0 else []:
        shutil.rmtree(old)


if __name__ == "__main__":
    print(f"Sicherung erstellt: {create()}")
    prune(int(os.environ.get("BACKUP_KEEP") or 14))
