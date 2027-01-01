"""Einladung annehmen und Passwort zurücksetzen, für API und Seiten."""

import hashlib

import bcrypt
import psycopg2.extras

from db import get_auth_connection
from helpers.audit import log_action

# bcrypt verarbeitet höchstens so viele Byte.
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 12


class AccountError(Exception):
    """`reason`: too_short, too_long, invalid oder inactive."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _hash_new(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AccountError("too_short")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise AccountError("too_long")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def accept_invite(token: str, password: str) -> None:
    pw_hash = _hash_new(password)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    conn = get_auth_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""
                SELECT i.id AS invite_id, i.user_id, u.tenant_id
                FROM auth.invites i
                JOIN auth.users u ON u.id = i.user_id
                LEFT JOIN auth.tenants t ON t.id = u.tenant_id
                WHERE i.invite_token_hash = %s
                  AND i.invite_accepted_at IS NULL
                  AND i.invite_expires > NOW()
                  AND u.is_active = TRUE
                  AND (u.tenant_id IS NULL OR t.is_active = TRUE)
                FOR UPDATE OF i
            """, (token_hash,))
            invite = cur.fetchone()
            if not invite:
                raise AccountError("invalid")
            cur.execute("""
                UPDATE auth.users
                SET password_hash = %s, must_change_password = FALSE,
                    failed_login_count = 0, locked_until = NULL
                WHERE id = %s
            """, (pw_hash, invite["user_id"]))
            cur.execute("UPDATE auth.invites SET invite_accepted_at = NOW() WHERE id = %s",
                        (invite["invite_id"],))
        conn.commit()
    finally:
        conn.close()
    log_action("invite_accepted", actor_user_id=invite["user_id"],
               tenant_id=invite["tenant_id"], target_type="user",
               target_id=invite["user_id"])


def reset_password(token: str, password: str) -> None:
    pw_hash = _hash_new(password)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    conn = get_auth_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Markieren und Prüfen in einer Anweisung: Ein Link wirkt nur einmal.
            cur.execute("""
                UPDATE auth.password_resets SET used_at = NOW()
                WHERE reset_token_hash = %s AND used_at IS NULL AND reset_expires > NOW()
                RETURNING user_id
            """, (token_hash,))
            reset = cur.fetchone()
            if not reset:
                raise AccountError("invalid")
            cur.execute("""
                UPDATE auth.users
                SET password_hash = %s, must_change_password = FALSE,
                    failed_login_count = 0, locked_until = NULL
                WHERE id = %s AND is_active = TRUE
                RETURNING id
            """, (pw_hash, reset["user_id"]))
            if not cur.fetchone():
                raise AccountError("inactive")
            cur.execute("UPDATE auth.refresh_tokens SET is_active = FALSE WHERE user_id = %s",
                        (reset["user_id"],))
        conn.commit()
    finally:
        conn.close()
    log_action("password_reset_done", target_type="user", target_id=reset["user_id"])
