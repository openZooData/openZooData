"""
helpers/publish_targets.py — Wohin ein Zoo veröffentlicht wird.

Eigenes Ziel aus zoo.zoo_settings, sonst die Ablage aus der .env. Gemeinsam für
die Verwaltungs-API und tools/publish_static.py.
"""

import base64
import hashlib
import os
from dataclasses import dataclass

import paramiko
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

COLUMNS = "public_url, sftp_host, sftp_port, sftp_user, sftp_dir, sftp_password, sftp_hostkey"


class PublishError(RuntimeError):
    """Meldung, die auch auf der Konfigurationsseite erscheinen darf."""


@dataclass(frozen=True)
class Target:
    public_url: str
    host: str
    port: int
    user: str
    directory: str
    password: str
    hostkey: str

    @property
    def location(self) -> str:
        """Kennung des Verzeichnisses. Zoos mit derselben teilen eine Zoo-Liste."""
        text = f"{self.host.lower()}|{self.port}|{self.user}|{self.directory.rstrip('/') or '/'}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]


def _cipher() -> Fernet:
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"ozd-sftp-password").derive(
        os.environ["JWT_SECRET"].encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(password: str) -> str:
    return _cipher().encrypt(password.encode()).decode()


def from_row(row) -> Target:
    """row in der Reihenfolge von COLUMNS. Unlesbares Passwort ergibt ein leeres."""
    public_url, host, port, user, directory, password, hostkey = row
    try:
        password = _cipher().decrypt(password.encode()).decode()
    except (InvalidToken, ValueError):
        password = ""
    return Target(public_url.rstrip("/"), host, port, user, directory, password, hostkey)


def from_env() -> Target | None:
    """Die Ablage aus der .env, None ohne PUBLISH_SFTP_HOST. Unvollständig: PublishError."""
    from helpers import public_status
    if not public_status.enabled():
        return None
    missing = public_status.missing_settings()
    if missing:
        raise PublishError("Einstellungen fehlen: " + ", ".join(missing))
    return Target(os.environ["PUBLIC_DELIVERY_URL"].rstrip("/"), os.environ["PUBLISH_SFTP_HOST"],
                  int(os.getenv("PUBLISH_SFTP_PORT") or 22), os.environ["PUBLISH_SFTP_USER"],
                  os.getenv("PUBLISH_SFTP_DIR") or ".", os.environ["PUBLISH_SFTP_PASSWORD"],
                  os.environ["PUBLISH_SFTP_HOSTKEY"])


def parse_hostkey(text: str):
    """(Art, Schlüssel) aus "ssh-ed25519 AAAA…"."""
    try:
        kind, data = text.split()[-2:]
        return kind, paramiko.PKey.from_type_string(kind, base64.b64decode(data, validate=True))
    except Exception as error:
        raise PublishError("Kein gültiger Server-Schlüssel (erwartet: \"ssh-ed25519 AAAA…\")") from error


def fingerprint(hostkey: str) -> str:
    """Wie ssh-keygen -l: SHA256:…"""
    _, key = parse_hostkey(hostkey)
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")


def fetch_hostkey(host: str, port: int) -> str:
    """Den Schlüssel des Servers lesen, ohne sich anzumelden."""
    try:
        transport = paramiko.Transport((host, port))
    except (OSError, paramiko.SSHException) as error:
        raise PublishError("Server nicht erreichbar") from error
    try:
        transport.start_client(timeout=10)
        key = transport.get_remote_server_key()
        return f"{key.get_name()} {key.get_base64()}"
    except (OSError, EOFError, paramiko.SSHException) as error:
        raise PublishError("Verbindung gescheitert") from error
    finally:
        transport.close()
