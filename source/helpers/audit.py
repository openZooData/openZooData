import logging
import uuid
import ipaddress
import json
from flask import request

# helpers/audit.py — Audit-Logging (Migration v7)
#
# Verwendung:
#   from helpers.audit import log_action
#   log_action("login_success", actor_user_id=user_id)
#   log_action("login_failed", actor_email=email, success=False, error_code="wrong_password")


def _get_actor_ip() -> str | None:
    try:
        return request.remote_addr
    except RuntimeError:
        return None


def _get_request_id() -> str | None:
    try:
        # Auf die Spaltenbreite gekürzt: sonst ginge der ganze Eintrag verloren.
        return (request.headers.get("X-Request-ID") or str(uuid.uuid4()))[:64]
    except RuntimeError:
        return None


def log_action(action: str, *, actor_user_id=None, actor_email=None,
               tenant_id=None, zoo_id=None, target_type=None, target_id=None,
               correlation_id=None, success=True, error_code=None, details=None):
    """
    Schreibt einen Eintrag in auth.audit_log.
    Schlägt nie fehl — Fehler werden nur geloggt.
    """
    from db import get_auth_connection
    conn = None
    try:
        conn = get_auth_connection()
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO auth.audit_log (
                    action, success, error_code,
                    actor_user_id, actor_email, actor_ip,
                    tenant_id, zoo_id,
                    target_type, target_id,
                    request_id, correlation_id, details
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                action, success, error_code,
                actor_user_id, actor_email, _get_actor_ip(),
                tenant_id, zoo_id,
                target_type, target_id,
                _get_request_id(), correlation_id,
                json.dumps(details) if details else None,
            ))
        conn.commit()
    except Exception:
        logging.exception(f"audit.log_action failed for action='{action}'")
    finally:
        if conn:
            conn.close()


def _shortened_ip(value: str) -> str | None:
    """IPv4 ohne letztes Oktett, IPv6 auf /48; Unlesbares wird entfernt."""
    try:
        address = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return None
    if address.version == 6 and address.ipv4_mapped:
        address = address.ipv4_mapped
    prefix = 24 if address.version == 4 else 48
    return str(ipaddress.ip_network(f"{address}/{prefix}", strict=False).network_address)


def anonymize_old_ips(days: int = 30) -> int | None:
    """
    DSGVO: IP-Adressen kürzen, die älter als `days` Tage sind.
    Gibt die Zahl der geänderten Adressen zurück, bei einem Fehler None.
    """
    from db import get_auth_connection
    conn = None
    try:
        conn = get_auth_connection()
        count = 0
        with conn.cursor() as cur:
            old = "created_at < NOW() - (%s * INTERVAL '1 day')"
            cur.execute(f"SELECT DISTINCT actor_ip FROM auth.audit_log "
                        f"WHERE actor_ip IS NOT NULL AND {old}", (days,))
            for (value,) in cur.fetchall():
                shortened = _shortened_ip(value)
                if shortened == value:
                    continue
                cur.execute(f"UPDATE auth.audit_log SET actor_ip = %s "
                            f"WHERE actor_ip = %s AND {old}", (shortened, value, days))
                count += cur.rowcount
        conn.commit()
        logging.info(f"audit: {count} IPs anonymisiert")
        return count
    except Exception:
        logging.exception("audit.anonymize_old_ips failed")
        return None
    finally:
        if conn:
            conn.close()


def archive_old_entries(months: int = 24) -> int:
    """
    Verschiebt Einträge älter als `months` Monate nach auth.audit_archive.
    Verwendet explizite Spaltenliste (Prio B correction_v1.md §8).
    """
    from db import get_auth_connection
    conn = None
    try:
        conn = get_auth_connection()
        with conn.cursor() as cur:
            cur.execute("""
                WITH moved AS (
                    DELETE FROM auth.audit_log
                    WHERE created_at < NOW() - (%s * INTERVAL '1 month')
                    RETURNING
                        id, action, success, error_code,
                        actor_user_id, actor_email, actor_ip, user_agent_hash,
                        tenant_id, zoo_id, target_type, target_id,
                        request_id, correlation_id, details, created_at
                )
                INSERT INTO auth.audit_archive (
                    id, action, success, error_code,
                    actor_user_id, actor_email, actor_ip, user_agent_hash,
                    tenant_id, zoo_id, target_type, target_id,
                    request_id, correlation_id, details, created_at
                )
                SELECT
                    id, action, success, error_code,
                    actor_user_id, actor_email, actor_ip, user_agent_hash,
                    tenant_id, zoo_id, target_type, target_id,
                    request_id, correlation_id, details, created_at
                FROM moved
            """, (months,))
            count = cur.rowcount
        conn.commit()
        logging.info(f"audit: {count} Einträge archiviert")
        return count
    except Exception:
        logging.exception("audit.archive_old_entries failed")
        return 0
    finally:
        if conn:
            conn.close()
