"""Seiten hinter den Links aus Einladung und Passwort-Reset (ZG-0077, ZG-0078)."""

import logging
import os

from flask import Blueprint, render_template_string, request

from extensions import limiter
from helpers import accounts

password_pages_bp = Blueprint("password_pages", __name__)

RESET_PATH = "/" + os.getenv("PASSWORD_RESET_PATH", "/admin/reset").strip("/")

MESSAGES = {
    "too_short": "Das Passwort braucht mindestens 12 Zeichen.",
    "too_long": "Das Passwort darf höchstens 72 Byte lang sein.",
    "invalid": "Der Link ist ungültig, abgelaufen oder wurde schon benutzt.",
    "inactive": "Das Konto ist deaktiviert.",
}

PAGE = """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenZooData – {{ title }}</title>
<style>
  body { font-family: -apple-system, system-ui, sans-serif; background: #f5f5f0; margin: 0; padding: 2rem 1rem; color: #1a1a1a; }
  main { max-width: 420px; margin: 0 auto; background: #fff; border-radius: 16px; padding: 1.5rem; }
  h1 { font-size: 1.3rem; margin-top: 0; }
  label { display: block; margin-bottom: .8rem; font-size: .9rem; }
  input { display: block; width: 100%; box-sizing: border-box; padding: .6rem; margin-top: .25rem; font-size: 1rem; }
  button { width: 100%; padding: .7rem; font-size: 1rem; }
  .error { color: #b00020; } .ok { color: #1b7f3b; }
</style>
</head>
<body>
<main>
  <h1>{{ title }}</h1>
  {% if done %}
  <p class="ok">Das Passwort ist gesetzt. Du kannst dich jetzt in ZooCreator anmelden.</p>
  {% else %}
  {% if error %}<p class="error">{{ error }}</p>{% endif %}
  <form method="post">
    <label>Neues Passwort (mindestens 12 Zeichen)<input type="password" name="new" autocomplete="new-password" minlength="12" required></label>
    <label>Neues Passwort wiederholen<input type="password" name="repeat" autocomplete="new-password" minlength="12" required></label>
    <button type="submit">Passwort setzen</button>
  </form>
  {% endif %}
</main>
</body>
</html>"""


def _page(title, status=200, **context):
    response = render_template_string(PAGE, title=title, **context)
    return response, status, {"Cache-Control": "no-store"}


def _handle(title, action, token):
    if request.method == "GET":
        return _page(title)
    password = request.form.get("new", "")
    if password != request.form.get("repeat", ""):
        return _page(title, 400, error="Die beiden Eingaben stimmen nicht überein.")
    try:
        action(token, password)
    except accounts.AccountError as error:
        return _page(title, 400, error=MESSAGES[error.reason])
    except Exception:
        logging.exception("Passwort-Seite")
        return _page(title, 500, error="Das hat nicht geklappt. Bitte später erneut versuchen.")
    return _page(title, done=True)


@password_pages_bp.route("/admin/invite/<token>", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def invite(token):
    return _handle("Zugang einrichten", accounts.accept_invite, token)


@password_pages_bp.route(RESET_PATH + "/<token>", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def reset(token):
    return _handle("Passwort zurücksetzen", accounts.reset_password, token)
