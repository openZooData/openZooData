#!/usr/bin/env python3
"""
tools/publish_static.py — Zoo-Liste, Feeds, Datenbanken und Medienpakete als
Dateien auf einen Webserver übertragen (SFTP).

    python3 tools/publish_static.py          überträgt, was sich geändert hat
    python3 tools/publish_static.py --all    vergleicht jede Datei mit der Ablage

Der Scheduler ruft das Werkzeug alle 30 Sekunden auf. Ohne PUBLISH_SFTP_HOST
tut es nichts. Die Adressen in der Ablage sind dieselben wie am Server:
/feed, /feed/<zoo>, /db/<zoo>, /media-bundle/<zoo>.
"""

import base64
import fcntl
import hashlib
import io
import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

import paramiko  # noqa: E402

from db import get_pg_connection  # noqa: E402
from helpers import public_status  # noqa: E402
from helpers.coordinates import is_valid_slug  # noqa: E402
from helpers.feed_xml import ZOO_COLUMNS, build_feed, zoo_list  # noqa: E402
from helpers.paths import SQLITE_DIR  # noqa: E402

RETRY_SECONDS = 600
VERIFY_SECONDS = 24 * 3600

_HEADERS = """<IfModule mod_headers.c>
    Header set Cache-Control "public, max-age=300"
    Header set Access-Control-Allow-Origin "*"
</IfModule>
"""
_UNCOMPRESSED = """<IfModule mod_env.c>
    SetEnv no-gzip 1
</IfModule>
"""
# Apache: GET /feed führt auf die Liste, Dateien ohne Endung bekommen ihren Typ.
HTACCESS = {
    "feed/.htaccess": 'DirectoryIndex index.json\nForceType application/rss+xml\n'
                      '<Files "index.json">\n    ForceType application/json\n</Files>\n' + _HEADERS,
    "db/.htaccess": "ForceType application/octet-stream\n" + _UNCOMPRESSED + _HEADERS,
    "media-bundle/.htaccess": "ForceType application/zip\n" + _UNCOMPRESSED + _HEADERS,
}


class PublishError(RuntimeError):
    """Meldung, die auch auf der Konfigurationsseite erscheinen darf."""


def _fingerprint(source) -> str:
    if isinstance(source, bytes):
        return hashlib.sha256(source).hexdigest()
    stat = source.stat()
    return f"{stat.st_size}-{stat.st_mtime_ns}"


def _load_zoos():
    """Aktive Zoos mit ihren letzten Exporten."""
    conn = get_pg_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(f"SELECT {ZOO_COLUMNS} FROM zoo.zoos WHERE is_active = TRUE ORDER BY name")
            zoos = cur.fetchall()
            cur.execute("SELECT to_regclass('zoo.zoo_exports') IS NOT NULL")
            exports = {}
            if cur.fetchone()[0]:
                for zoo in zoos:
                    cur.execute("SELECT version, file_size, exported_at, changelog FROM zoo.zoo_exports "
                                "WHERE zoo_slug = %s ORDER BY version DESC LIMIT 5", (zoo[1],))
                    exports[zoo[1]] = cur.fetchall()
        return zoos, exports
    finally:
        conn.close()


def desired_files(base_url: str, state: dict):
    """
    Liefert (Dateien, aktive Slugs). Dateien ist eine Liste von (Ziel, Quelle)
    in der Reihenfolge der Übertragung: erst alles, worauf ein Feed verweist,
    dann die Feeds, zuletzt die Liste.
    """
    zoos, exports = _load_zoos()
    local_url = (os.getenv("PUBLIC_BASE_URL") or "").rstrip("/")
    downloads, feeds, listed, active = [], [], [], set()
    for zoo in zoos:
        slug, name, data_version, media_version, icon_url = zoo[1], zoo[2], zoo[7], zoo[8], zoo[9]
        if not is_valid_slug(slug):
            continue
        active.add(slug)
        database = Path(SQLITE_DIR) / f"{slug}.sqlite.gz"
        if not database.is_file():
            # Nicht veröffentlicht. Was schon in der Ablage liegt, bleibt dort.
            if f"feed/{slug}" in state.get("files", {}):
                listed.append((slug, name, data_version))
            continue
        downloads.append((f"db/{slug}", database))
        bundle = Path(SQLITE_DIR) / f"{slug}_media_v{media_version}.zip"
        if bundle.is_file():
            downloads.append((f"media-bundle/{slug}", bundle))
        stat = database.stat()
        items = exports.get(slug) or [
            (data_version, stat.st_size, datetime.fromtimestamp(stat.st_mtime, timezone.utc), None)]
        # Ein Icon mit der lokalen Adresse wäre von außen nicht erreichbar.
        if icon_url and local_url and icon_url.startswith(local_url):
            zoo = (*zoo[:9], None)
        feeds.append((f"feed/{slug}", build_feed(zoo, items, base_url).encode()))
        listed.append((slug, name, data_version))
    index = json.dumps(zoo_list(listed, base_url), ensure_ascii=False, indent=2).encode()
    htaccess = [(path, text.encode()) for path, text in HTACCESS.items()]
    return htaccess + downloads + feeds + [("feed/index.json", index)], active


class Target:
    """Die Ablage. Zugangsdaten gehen nur an den Server mit dem hinterlegten Schlüssel."""

    def __init__(self):
        host = os.environ["PUBLISH_SFTP_HOST"]
        port = int(os.getenv("PUBLISH_SFTP_PORT") or 22)
        self.root = (os.getenv("PUBLISH_SFTP_DIR") or ".").rstrip("/") or "/"
        try:
            kind, data = os.environ["PUBLISH_SFTP_HOSTKEY"].split()[-2:]
            expected = paramiko.PKey.from_type_string(kind, base64.b64decode(data))
        except Exception as error:
            raise PublishError("PUBLISH_SFTP_HOSTKEY ist kein Server-Schlüssel "
                               "(erwartet: \"ssh-ed25519 AAAA…\")") from error
        try:
            self.transport = paramiko.Transport((host, port))
        except (OSError, paramiko.SSHException) as error:
            raise PublishError("Server nicht erreichbar") from error
        try:
            # Den Server auf die hinterlegte Schlüsselart festlegen.
            options = self.transport.get_security_options()
            options.key_types = (("rsa-sha2-512", "rsa-sha2-256") if kind == "ssh-rsa" else (kind,))
            self.transport.start_client(timeout=30)
            if self.transport.get_remote_server_key().asbytes() != expected.asbytes():
                raise PublishError("Der Server zeigt einen anderen Schlüssel als hinterlegt")
            self.transport.auth_password(os.environ["PUBLISH_SFTP_USER"], os.environ["PUBLISH_SFTP_PASSWORD"])
            self.sftp = paramiko.SFTPClient.from_transport(self.transport)
            self.sftp.get_channel().settimeout(120)
        except paramiko.AuthenticationException as error:
            self.close()
            raise PublishError("Anmeldung abgelehnt") from error
        except (OSError, paramiko.SSHException) as error:
            self.close()
            raise PublishError("Verbindung gescheitert") from error
        except PublishError:
            self.close()
            raise

    def close(self):
        self.transport.close()

    def _path(self, name):
        return f"{self.root.rstrip('/')}/{name}"

    def size(self, name):
        try:
            return self.sftp.stat(self._path(name)).st_size
        except FileNotFoundError:
            return None

    def put(self, name, source):
        """Vollständig unter einem Zwischennamen hochladen, dann ersetzen."""
        folder = self._path(name.rsplit("/", 1)[0])
        try:
            self.sftp.stat(folder)
        except FileNotFoundError:
            self.sftp.mkdir(folder, 0o755)
        target, partial = self._path(name), self._path(name) + ".part"
        data = io.BytesIO(source) if isinstance(source, bytes) else source.open("rb")
        with data:
            self.sftp.putfo(data, partial, confirm=True)
        self.sftp.chmod(partial, 0o644)
        try:
            self.sftp.posix_rename(partial, target)
        except OSError:
            # Ohne die Erweiterung überschreibt rename nicht.
            self.remove(name)
            self.sftp.rename(partial, target)

    def remove(self, name):
        try:
            self.sftp.remove(self._path(name))
        except FileNotFoundError:
            pass


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _slug_of(name: str):
    folder, _, file = name.partition("/")
    return None if file in (".htaccess", "index.json") else file


def sync(verify: bool = False) -> int:
    """Gleicht die Ablage an. Gibt die Zahl der geänderten Dateien zurück."""
    missing = public_status.missing_settings()
    if missing:
        raise PublishError("Einstellungen fehlen: " + ", ".join(missing))
    base_url = os.environ["PUBLIC_DELIVERY_URL"].rstrip("/")
    state = public_status.read()
    known = state.get("files", {})
    files, active = desired_files(base_url, state)
    wanted = {name: _fingerprint(source) for name, source in files}
    stale = [name for name in known if _slug_of(name) not in (None, *active)]

    verify = verify or time.time() - state.get("verified_at", 0) > VERIFY_SECONDS
    pending = [(n, s) for n, s in files if known.get(n) != wanted[n]]
    if not pending and not stale and not verify:
        return 0

    # Nach einem Fehler nicht alle 30 Sekunden neu anmelden.
    digest = hashlib.sha256(json.dumps([wanted, stale], sort_keys=True).encode()).hexdigest()
    failure = state.get("error")
    if failure and failure["digest"] == digest and time.time() - failure["time"] < RETRY_SECONDS:
        return 0

    changed = 0
    try:
        target = Target()
        try:
            for name, source in files:
                if known.get(name) == wanted[name]:
                    if not verify:
                        continue
                    size = len(source) if isinstance(source, bytes) else source.stat().st_size
                    if target.size(name) == size:
                        continue
                target.put(name, source)
                known[name] = wanted[name]
                changed += 1
                logging.info("Übertragen: %s", name)
            for name in stale:
                target.remove(name)
                del known[name]
                changed += 1
                logging.info("Entfernt: %s", name)
        finally:
            target.close()
    except Exception as error:
        message = str(error) if isinstance(error, PublishError) else f"Übertragung gescheitert ({type(error).__name__})"
        state.update(files=known, error={"message": message, "at": _now(), "time": time.time(), "digest": digest})
        public_status.write(state)
        raise PublishError(message) from error

    state.update(files=known, error=None)
    if changed or not state.get("success_at"):
        state["success_at"] = _now()
    if verify:
        state["verified_at"] = time.time()
    public_status.write(state)
    return changed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [publish] %(message)s", stream=sys.stdout)
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    if not public_status.enabled():
        return 0
    lock = public_status.state_path().with_suffix(".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            sync(verify="--all" in sys.argv[1:])
        except PublishError as error:
            logging.error("%s", error)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
