#!/usr/bin/env python3
"""
tools/publish_static.py — Zoo-Liste, Feeds, Datenbanken und Medienpakete als
Dateien auf einen Webserver übertragen (SFTP).

    python3 tools/publish_static.py          überträgt, was sich geändert hat
    python3 tools/publish_static.py --all    vergleicht jede Datei mit der Ablage

Der Scheduler ruft das Werkzeug alle 30 Sekunden auf. Jeder Zoo geht an sein
eigenes Ziel (zoo.zoo_settings), sonst an die Ablage aus der .env. Ohne beides
tut es nichts. Die Adressen in der Ablage sind dieselben wie am Server:
/feed, /feed/<zoo>, /db/<zoo>, /media-bundle/<zoo>.
"""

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
from helpers import public_status, publish_targets  # noqa: E402
from helpers.coordinates import is_valid_slug  # noqa: E402
from helpers.feed_xml import ZOO_COLUMNS, build_feed, zoo_list  # noqa: E402
from helpers.paths import SQLITE_DIR  # noqa: E402
from helpers.publish_targets import PublishError  # noqa: E402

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


def _load_targets():
    """(eigene Ziele je Slug, frühere Ziele als (id, Slug, Ziel))."""
    conn = get_pg_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT to_regclass('zoo.zoo_settings') IS NOT NULL")
            if not cur.fetchone()[0]:
                return {}, []
            columns = publish_targets.COLUMNS
            cur.execute(f"SELECT z.slug, {columns} FROM zoo.zoo_settings s "
                        "JOIN zoo.zoos z ON z.id = s.zoo_id WHERE s.sftp_host IS NOT NULL")
            own = {row[0]: publish_targets.from_row(row[1:]) for row in cur.fetchall()}
            cur.execute(f"SELECT r.id, z.slug, {columns} FROM zoo.publish_retired r "
                        "JOIN zoo.zoos z ON z.id = r.zoo_id")
            retired = [(row[0], row[1], publish_targets.from_row(row[2:])) for row in cur.fetchall()]
        return own, retired
    finally:
        conn.close()


def _forget_retired(ids):
    conn = get_pg_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM zoo.publish_retired WHERE id = ANY(%s)", (ids,))
    finally:
        conn.close()


def _zoo_files(zoo, items, base_url: str):
    """(Downloads, Feed) eines veröffentlichten Zoos für eine öffentliche Adresse."""
    slug, media_version, icon_url = zoo[1], zoo[8], zoo[9]
    local_url = (os.getenv("PUBLIC_BASE_URL") or "").rstrip("/")
    database = Path(SQLITE_DIR) / f"{slug}.sqlite.gz"
    downloads = [(f"db/{slug}", database)]
    bundle = Path(SQLITE_DIR) / f"{slug}_media_v{media_version}.zip"
    if bundle.is_file():
        downloads.append((f"media-bundle/{slug}", bundle))
    stat = database.stat()
    items = items or [(zoo[7], stat.st_size, datetime.fromtimestamp(stat.st_mtime, timezone.utc), None)]
    # Ein Icon mit der lokalen Adresse wäre von außen nicht erreichbar.
    if icon_url and local_url and icon_url.startswith(local_url):
        zoo = (*zoo[:9], None)
    return downloads, (f"feed/{slug}", build_feed(zoo, items, base_url).encode())


class Connection:
    """Eine Ablage. Zugangsdaten gehen nur an den Server mit dem hinterlegten Schlüssel."""

    def __init__(self, conf):
        self.root = conf.directory.rstrip("/") or "/"
        if not conf.password:
            raise PublishError("Passwort nicht lesbar, bitte neu eingeben")
        kind, expected = publish_targets.parse_hostkey(conf.hostkey)
        try:
            self.transport = paramiko.Transport((conf.host, conf.port))
        except (OSError, paramiko.SSHException) as error:
            raise PublishError("Server nicht erreichbar") from error
        try:
            # Den Server auf die hinterlegte Schlüsselart festlegen.
            options = self.transport.get_security_options()
            options.key_types = (("rsa-sha2-512", "rsa-sha2-256") if kind == "ssh-rsa" else (kind,))
            self.transport.start_client(timeout=30)
            if self.transport.get_remote_server_key().asbytes() != expected.asbytes():
                raise PublishError("Der Server zeigt einen anderen Schlüssel als hinterlegt")
            self.transport.auth_password(conf.user, conf.password)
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


def _plan(state):
    """
    Was wo liegen soll. Gibt je Verzeichnis die Dateien (Ziel, Quelle, Zugang) in
    der Reihenfolge der Übertragung, die zu entfernenden (Ziel, Zugang) und die
    Zoos zurück, dazu die früheren Ziele.
    """
    zoos, exports = _load_zoos()
    own, retired = _load_targets()
    problem = None
    try:
        default = publish_targets.from_env()
    except PublishError as error:
        default, problem = None, error
    if problem and not own and not retired:
        raise problem

    active, place = {}, {}
    for zoo in zoos:
        slug = zoo[1]
        if not is_valid_slug(slug):
            continue
        conf = own.get(slug) or default
        active[slug] = (zoo, conf)
        if conf:
            place[slug] = conf.location

    locations = {}
    for conf in [*own.values(), *([default] if default else []), *[r[2] for r in retired]]:
        locations.setdefault(conf.location, {"conf": conf, "downloads": [], "feeds": [], "listed": []})
    # Der Stand der Ablage aus der .env steht wie bisher auf der obersten Ebene.
    for location, entry in locations.items():
        entry["default"] = bool(default) and location == default.location
        entry["bucket"] = state if entry["default"] else state.setdefault("targets", {}).setdefault(location, {})

    for slug, (zoo, conf) in active.items():
        if not conf:
            continue
        entry = locations[conf.location]
        if not (Path(SQLITE_DIR) / f"{slug}.sqlite.gz").is_file():
            # Nicht veröffentlicht. Was schon in der Ablage liegt, bleibt dort.
            if f"feed/{slug}" in entry["bucket"].get("files", {}):
                entry["listed"].append((slug, zoo[2], zoo[7], conf))
            continue
        downloads, feed = _zoo_files(zoo, exports.get(slug), conf.public_url)
        entry["downloads"] += [(name, source, conf) for name, source in downloads]
        entry["feeds"].append((*feed, conf))
        entry["listed"].append((slug, zoo[2], zoo[7], conf))

    for location, entry in locations.items():
        known = entry["bucket"].get("files", {})
        conf = entry["listed"][0][3] if entry["listed"] else entry["conf"]
        entry["stale"] = []
        for name in known:
            slug = _slug_of(name)
            # Zoos ohne Ziel, deaktivierte und weggezogene räumen auf.
            if slug is not None and place.get(slug) != location:
                former = next((r[2] for r in retired if r[1] == slug and r[2].location == location), conf)
                entry["stale"].append((name, former))
        entry["files"] = []
        if entry["listed"] or known or entry["default"]:
            index = [item for slug, name, version, c in entry["listed"]
                     for item in zoo_list([(slug, name, version)], c.public_url)]
            entry["files"] = ([(path, text.encode(), conf) for path, text in HTACCESS.items()]
                              + entry["downloads"] + entry["feeds"]
                              + [("feed/index.json", json.dumps(index, ensure_ascii=False, indent=2).encode(), conf)])
    return locations, retired, place


def _transfer(entry, verify: bool):
    """Gleicht ein Verzeichnis an. Gibt (geänderte Dateien, Fehlermeldung) zurück."""
    bucket = entry["bucket"]
    known = bucket.setdefault("files", {})
    files, stale = entry["files"], entry["stale"]
    wanted = {name: _fingerprint(source) for name, source, _ in files}
    verify = verify or time.time() - bucket.get("verified_at", 0) > VERIFY_SECONDS
    pending = [n for n, _, _ in files if known.get(n) != wanted[n]]
    if not files or (not pending and not stale and not verify):
        return 0, None

    # Nach einem Fehler nicht alle 30 Sekunden neu anmelden.
    access = sorted({(c.password, c.hostkey) for _, _, c in files} | {(c.password, c.hostkey) for _, c in stale})
    digest = hashlib.sha256(json.dumps([wanted, [n for n, _ in stale], access], sort_keys=True).encode()).hexdigest()
    failure = bucket.get("error")
    if failure and failure["digest"] == digest and time.time() - failure["time"] < RETRY_SECONDS:
        return 0, None

    # Je Zugang eine Verbindung. Ein gescheiterter hält die anderen nicht auf.
    connections, failed, messages, changed = {}, set(), [], 0

    def attempt(conf, action):
        key = (conf.password, conf.hostkey)
        if key in failed:
            return False
        try:
            if key not in connections:
                connections[key] = Connection(conf)
            action(connections[key])
            return True
        except Exception as error:
            failed.add(key)
            messages.append(str(error) if isinstance(error, PublishError)
                            else f"Übertragung gescheitert ({type(error).__name__})")
            return False

    def upload(name, source, conf):
        def action(connection):
            nonlocal changed
            if known.get(name) == wanted[name]:
                size = len(source) if isinstance(source, bytes) else source.stat().st_size
                if connection.size(name) == size:
                    return
            connection.put(name, source)
            known[name] = wanted[name]
            changed += 1
            logging.info("Übertragen: %s", name)
        if known.get(name) != wanted[name] or verify:
            attempt(conf, action)

    try:
        *content, index = files
        for item in content:
            upload(*item)
        # Die Liste erst, wenn alles steht, worauf sie verweist.
        if not messages:
            upload(*index)
        for name, conf in stale:
            def remove(connection, name=name):
                nonlocal changed
                connection.remove(name)
                del known[name]
                changed += 1
                logging.info("Entfernt: %s", name)
            attempt(conf, remove)
    finally:
        for connection in connections.values():
            connection.close()

    if messages:
        bucket["error"] = {"message": messages[0], "at": _now(), "time": time.time(), "digest": digest,
                           "zoos": sorted(slug for slug, *_ in entry["listed"])}
        return changed, messages[0]
    bucket["error"] = None
    if changed or not bucket.get("success_at"):
        bucket["success_at"] = _now()
    if verify:
        bucket["verified_at"] = time.time()
    return changed, None


def sync(verify: bool = False) -> int:
    """Gleicht die Ablagen an. Gibt die Zahl der geänderten Dateien zurück."""
    state = public_status.read()
    before = json.dumps(state, sort_keys=True)
    locations, retired, place = _plan(state)
    if not locations:
        return 0
    changed, errors = 0, []
    for entry in locations.values():
        count, error = _transfer(entry, verify)
        changed += count
        if error:
            errors.append(error)

    # Aufgeräumt: Das frühere Ziel und sein Passwort werden nicht mehr gebraucht.
    done = [row_id for row_id, slug, conf in retired
            if place.get(slug) == conf.location or not any(
                f"{folder}/{slug}" in locations[conf.location]["bucket"].get("files", {})
                for folder in ("feed", "db", "media-bundle"))]
    if json.dumps(state, sort_keys=True) != before:
        public_status.write(state)
    if done:
        _forget_retired(done)
    if errors:
        raise PublishError("; ".join(errors))
    return changed


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [publish] %(message)s", stream=sys.stdout)
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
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
