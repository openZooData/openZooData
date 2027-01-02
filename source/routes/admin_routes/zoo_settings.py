"""
admin_routes/zoo_settings.py — Einstellungen je Zoo: Veröffentlichungsziel und
Analytics-Adresse. Nur super_admin und der tenant_admin des Zoos.
"""

import logging
import re

import psycopg2.extras
from flask import Blueprint, jsonify, request

from db import get_pg_connection
from extensions import limiter
from helpers import public_status, publish_targets
from helpers.audit import log_action
from helpers.coordinates import is_valid_slug
from helpers.publish_targets import PublishError
from routes.admin_routes.helpers import _get_zoo_id_by_slug, _require_can_manage_zoo

admin_zoo_settings_bp = Blueprint("admin_zoo_settings_bp", __name__)

_HOST = re.compile(r"^[A-Za-z0-9._:-]{1,255}$")


class Invalid(ValueError):
    pass


def _managed_zoo(zoo):
    """(zoo_id, actor_id, None) oder (None, None, Fehlerantwort)."""
    if not is_valid_slug(zoo):
        return None, None, (jsonify({"error": "Invalid zoo identifier"}), 400)
    try:
        zoo_id = _get_zoo_id_by_slug(zoo)
    except ValueError:
        return None, None, (jsonify({"error": "Zoo not found"}), 404)
    actor_id, err = _require_can_manage_zoo(zoo_id)
    return zoo_id, actor_id, err


def _text(data, field, label, required=True):
    value = data.get(field)
    value = "" if value is None else str(value).strip()
    if required and not value:
        raise Invalid(f"{label} fehlt")
    if len(value) > 255 or any(ord(c) < 32 for c in value):
        raise Invalid(f"{label} ist ungültig")
    return value


def _https(value, label):
    if not re.match(r"^https://[^\s/?#]+[^\s?#]*$", value) or len(value) > 255:
        raise Invalid(f"{label} muss mit https:// beginnen")
    return value.rstrip("/")


def _host_and_port(data):
    host = _text(data, "host", "Server")
    if not _HOST.match(host):
        raise Invalid("Server ist ungültig")
    port = data.get("port")
    port = 22 if port in (None, "") else port
    if isinstance(port, bool) or not str(port).isdigit() or not 1 <= int(port) <= 65535:
        raise Invalid("Port ist ungültig")
    return host, int(port)


def _row(cur, zoo_id):
    cur.execute("SELECT * FROM zoo.zoo_settings WHERE zoo_id = %s", (zoo_id,))
    return cur.fetchone()


def _status(target, slug):
    """Stand der Übertragung für das wirksame Ziel."""
    if target is None:
        return None
    state = public_status.read()
    try:
        default = publish_targets.from_env()
    except PublishError:
        default = None
    if default and default.location == target.location:
        bucket = state
    else:
        bucket = (state.get("targets") or {}).get(target.location) or {}
    error = bucket.get("error") or {}
    published = f"feed/{slug}" in bucket.get("files", {})
    return {"published": published, "success_at": bucket.get("success_at") if published else None,
            "error": error.get("message"), "failed_at": error.get("at")}


@admin_zoo_settings_bp.route("/api/v1/admin/zoos/<zoo>/settings", methods=["GET"])
@limiter.limit("60 per minute")
def get_settings(zoo):
    zoo_id, _, err = _managed_zoo(zoo)
    if err: return err

    conn = None
    try:
        conn = get_pg_connection()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            row = _row(cur, zoo_id) or {}
        publish, target = None, None
        if row.get("sftp_host"):
            target = publish_targets.from_row([row[c] for c in publish_targets.COLUMNS.split(", ")])
            publish = {"public_url": target.public_url, "host": target.host, "port": target.port,
                       "username": target.user, "directory": target.directory,
                       "has_password": bool(target.password), "hostkey": target.hostkey,
                       "fingerprint": publish_targets.fingerprint(target.hostkey)}
        else:
            try:
                target = publish_targets.from_env()
            except PublishError:
                pass
        return jsonify({"analytics_url": row.get("analytics_url"), "publish": publish,
                        "has_default_target": publish is None and target is not None,
                        "status": _status(target, zoo)}), 200
    except Exception:
        logging.exception("Exception in GET /admin/zoos/<zoo>/settings")
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if conn: conn.close()


@admin_zoo_settings_bp.route("/api/v1/admin/zoos/<zoo>/settings/hostkey", methods=["POST"])
@limiter.limit("10 per minute")
def read_hostkey(zoo):
    """Schlüssel des Servers zum Bestätigen. Es wird weder angemeldet noch gespeichert."""
    _, _, err = _managed_zoo(zoo)
    if err: return err
    try:
        host, port = _host_and_port(request.get_json(silent=True) or {})
        hostkey = publish_targets.fetch_hostkey(host, port)
    except (Invalid, PublishError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"hostkey": hostkey, "fingerprint": publish_targets.fingerprint(hostkey)}), 200


def _new_target(data, old):
    """Spaltenwerte des Ziels aus der Anfrage; old ist die bisherige Zeile oder None."""
    if not isinstance(data, dict):
        raise Invalid("publish muss ein Objekt oder null sein")
    host, port = _host_and_port(data)
    user = _text(data, "username", "Benutzer")
    values = {"public_url": _https(_text(data, "public_url", "Öffentliche Adresse"), "Öffentliche Adresse"),
              "sftp_host": host, "sftp_port": port, "sftp_user": user,
              "sftp_dir": _text(data, "directory", "Verzeichnis", required=False) or ".",
              "sftp_hostkey": _text_key(data)}
    password = data.get("password")
    if password:
        if not isinstance(password, str) or len(password) > 255:
            raise Invalid("Passwort ist ungültig")
        values["sftp_password"] = publish_targets.encrypt(password)
    elif old and old["sftp_host"] and (old["sftp_host"], old["sftp_port"], old["sftp_user"]) == (host, port, user):
        values["sftp_password"] = old["sftp_password"]
    else:
        # Sonst ginge das gespeicherte Passwort an einen anderen Server oder Benutzer.
        raise Invalid("Passwort fehlt")
    return values


def _text_key(data):
    value = str(data.get("hostkey") or "").strip()
    if not value:
        raise Invalid("Server-Schlüssel ist nicht bestätigt")
    publish_targets.parse_hostkey(value)
    return value


def _location(values):
    return publish_targets.Target(values["public_url"], values["sftp_host"], values["sftp_port"],
                                  values["sftp_user"], values["sftp_dir"], "", "").location


@admin_zoo_settings_bp.route("/api/v1/admin/zoos/<zoo>/settings", methods=["PUT"])
@limiter.limit("30 per minute")
def put_settings(zoo):
    """Fehlende Felder bleiben, null entfernt."""
    zoo_id, actor_id, err = _managed_zoo(zoo)
    if err: return err

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"error": "No fields to update"}), 400
    unknown = set(data) - {"analytics_url", "publish"}
    if unknown:
        return jsonify({"error": f"Unknown fields: {', '.join(sorted(unknown))}"}), 400

    conn = None
    try:
        conn = get_pg_connection()
        with conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("INSERT INTO zoo.zoo_settings (zoo_id) VALUES (%s) ON CONFLICT DO NOTHING", (zoo_id,))
            cur.execute("SELECT * FROM zoo.zoo_settings WHERE zoo_id = %s FOR UPDATE", (zoo_id,))
            old = cur.fetchone()
            changes = {}
            if "analytics_url" in data:
                url = data["analytics_url"]
                changes["analytics_url"] = _https(str(url).strip(), "Analytics-Server") if url else None
            if "publish" in data:
                if data["publish"] is None:
                    changes.update({c: None for c in publish_targets.COLUMNS.split(", ")})
                else:
                    changes.update(_new_target(data["publish"], old))
                # Das bisherige eigene Ziel muss noch aufgeräumt werden.
                moved = old["sftp_host"] and (
                    data["publish"] is None or _location(changes) != _location(old))
                if moved:
                    columns = publish_targets.COLUMNS
                    cur.execute(f"INSERT INTO zoo.publish_retired (zoo_id, {columns}) "
                                f"SELECT zoo_id, {columns} FROM zoo.zoo_settings WHERE zoo_id = %s", (zoo_id,))
            assignments = ", ".join(f"{column} = %s" for column in changes)
            cur.execute(f"UPDATE zoo.zoo_settings SET {assignments} WHERE zoo_id = %s",
                        [*changes.values(), zoo_id])
        log_action("zoo_settings_updated", actor_user_id=actor_id,
                   target_type="zoo", target_id=zoo_id,
                   details={"slug": zoo, "fields": sorted(data)})
        return jsonify({"message": "Settings saved"}), 200
    except (Invalid, PublishError) as error:
        return jsonify({"error": str(error)}), 400
    except Exception:
        logging.exception("Exception in PUT /admin/zoos/<zoo>/settings")
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if conn: conn.close()
