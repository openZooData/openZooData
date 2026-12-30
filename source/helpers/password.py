"""Passwort mit E-Mail und bisherigem Passwort ändern."""

from datetime import datetime, timezone

import bcrypt
import psycopg2.extras

from db import get_auth_connection
from helpers.audit import log_action
from routes.auth import LOCKOUT_MINUTES, MAX_FAILED_LOGINS

# Gleiche Meldung für unbekannte, gesperrte und falsche Angaben.
_REFUSED = "E-Mail oder bisheriges Passwort sind falsch, oder das Konto ist vorübergehend gesperrt."


class PasswordError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def change_password(email: str, current: str, new: str) -> None:
    email = email.strip().lower()
    if len(new) < 12 or len(new.encode()) > 72:
        raise PasswordError("Das neue Passwort braucht mindestens 12 Zeichen (höchstens 72 Byte).")
    if new == current:
        raise PasswordError("Das neue Passwort muss sich vom bisherigen unterscheiden.")

    conn = get_auth_connection()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""
                SELECT id, password_hash, is_active, failed_login_count, locked_until
                FROM auth.users WHERE email = %s FOR UPDATE
            """, (email,))
            user = cur.fetchone()
            locked = user and user["locked_until"] and user["locked_until"] > datetime.now(timezone.utc)
            if not user or not user["is_active"] or locked:
                log_action("password_change_failed", actor_email=email, success=False,
                           error_code="account_locked" if locked else "user_not_found_or_inactive")
                raise PasswordError(_REFUSED, 403)

            if not bcrypt.checkpw(current.encode()[:72], user["password_hash"].encode()):
                # Fehlversuche zählen wie bei der Anmeldung.
                count = (user["failed_login_count"] or 0) + 1
                cur.execute("""
                    UPDATE auth.users SET failed_login_count = %s,
                        locked_until = CASE WHEN %s THEN NOW() + (%s * INTERVAL '1 minute')
                                            ELSE locked_until END
                    WHERE id = %s
                """, (count, count >= MAX_FAILED_LOGINS, LOCKOUT_MINUTES, user["id"]))
                conn.commit()
                log_action("password_change_failed", actor_user_id=user["id"], success=False,
                           error_code="wrong_password")
                raise PasswordError(_REFUSED, 403)

            cur.execute("""
                UPDATE auth.users
                SET password_hash = %s, must_change_password = FALSE,
                    failed_login_count = 0, locked_until = NULL
                WHERE id = %s
            """, (bcrypt.hashpw(new.encode(), bcrypt.gensalt()).decode(), user["id"]))
            cur.execute("UPDATE auth.refresh_tokens SET is_active = FALSE WHERE user_id = %s",
                        (user["id"],))
        conn.commit()
        log_action("password_changed", actor_user_id=user["id"])
    finally:
        conn.close()
