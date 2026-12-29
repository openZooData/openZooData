#!/usr/bin/env python3
"""
tools/create_admin.py — ersten Super-Admin anlegen.

Liest ADMIN_EMAIL und ADMIN_PASSWORD. Gibt es bereits einen Benutzer,
wird nichts angelegt oder verändert.
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from helpers.env_loader import load_env  # noqa: E402

load_env()

import bcrypt  # noqa: E402

from db import get_auth_connection  # noqa: E402


def main() -> int:
    email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")

    conn = get_auth_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("LOCK TABLE auth.users IN EXCLUSIVE MODE")
            cur.execute("SELECT EXISTS (SELECT 1 FROM auth.users)")
            if cur.fetchone()[0]:
                print("Benutzer vorhanden, kein Admin angelegt")
                return 0

            missing = [name for name, value in
                       (("ADMIN_EMAIL", email), ("ADMIN_PASSWORD", password)) if not value]
            if missing:
                print("FEHLER: Für die Erstinstallation fehlen: " + ", ".join(missing), file=sys.stderr)
                return 1
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                print("FEHLER: ADMIN_EMAIL ist keine E-Mail-Adresse", file=sys.stderr)
                return 1
            if len(password) < 12 or len(password.encode()) > 72:
                print("FEHLER: ADMIN_PASSWORD braucht 12 Zeichen und höchstens 72 Byte", file=sys.stderr)
                return 1

            password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
            cur.execute("""
                INSERT INTO auth.users (email, password_hash, display_name, must_change_password)
                VALUES (%s, %s, 'Administrator', FALSE) RETURNING id
            """, (email, password_hash))
            cur.execute(
                "INSERT INTO auth.user_global_roles (user_id, role) VALUES (%s, 'super_admin')",
                (cur.fetchone()[0],),
            )
            print(f"Super-Admin angelegt: {email}")
            return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
