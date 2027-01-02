"""
Konfigurationsseite (eigener Dienst, Port 5002).

Zeigt die Server-Adresse als QR-Code für ZooCreator und ändert Passwörter.
Getrennt von der API, damit sich der Port unabhängig sperren lässt.
"""

import base64
import io
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from helpers.env_loader import load_env
load_env()

import qrcode
from flask import Flask, render_template_string, request
from werkzeug.middleware.proxy_fix import ProxyFix

from extensions import limiter
from helpers import public_status
from helpers.password import PasswordError, change_password

logging.basicConfig(stream=sys.stdout, level=logging.WARNING,
                    format="%(asctime)s %(levelname)s:%(name)s:%(message)s")

PUBLIC_BASE_URL = os.environ["PUBLIC_BASE_URL"].rstrip("/")

app = Flask(__name__)
if int(os.getenv("TRUSTED_PROXIES") or 0) > 0:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=int(os.environ["TRUSTED_PROXIES"]), x_proto=1)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
limiter.init_app(app)

PAGE = """<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>OpenZooData – Konfiguration</title>
<style>
  body { font-family: -apple-system, system-ui, sans-serif; background: #f5f5f0; margin: 0; padding: 2rem 1rem; color: #1a1a1a; }
  main { max-width: 420px; margin: 0 auto; }
  section { background: #fff; border-radius: 16px; padding: 1.5rem; margin-bottom: 1.5rem; }
  h1 { font-size: 1.4rem; } h2 { font-size: 1.1rem; margin-top: 0; }
  img { display: block; width: 240px; height: 240px; margin: 0 auto 1rem; }
  code { display: block; word-break: break-all; text-align: center; }
  label { display: block; margin-bottom: .8rem; font-size: .9rem; }
  input { display: block; width: 100%; box-sizing: border-box; padding: .6rem; margin-top: .25rem; font-size: 1rem; }
  button { width: 100%; padding: .7rem; font-size: 1rem; }
  .error { color: #b00020; } .ok { color: #1b7f3b; }
</style>
</head>
<body>
<main>
  <h1>OpenZooData – Konfiguration</h1>
  <section>
    <h2>ZooCreator verbinden</h2>
    <img src="data:image/png;base64,{{ qr }}" alt="QR-Code mit der Server-Adresse">
    <p>In ZooCreator unter <strong>Einstellungen → QR-Code scannen</strong>.</p>
    <code>{{ url }}</code>
  </section>
  {% if upload %}
  <section>
    <h2>Öffentliche Ablage</h2>
    {% if upload.error %}<p class="error">{{ upload.error }} ({{ upload.failed_at }})</p>{% endif %}
    {% for t in upload.targets %}<p class="error">{{ t.zoos }}: {{ t.message }} ({{ t.failed_at }})</p>{% endfor %}
    {% if upload.success_at %}<p class="ok">Zuletzt übertragen: {{ upload.success_at }}</p>
    {% elif not upload.error and not upload.targets %}<p>Noch nichts übertragen.</p>{% endif %}
  </section>
  {% endif %}
  <section>
    <h2>Passwort ändern</h2>
    {% if error %}<p class="error">{{ error }}</p>{% endif %}
    {% if done %}<p class="ok">Das Passwort ist geändert. Bitte in ZooCreator neu anmelden.</p>{% endif %}
    <form method="post" action="password">
      <label>E-Mail<input type="email" name="email" autocomplete="username" required></label>
      <label>Bisheriges Passwort<input type="password" name="current" autocomplete="current-password" required></label>
      <label>Neues Passwort (mindestens 12 Zeichen)<input type="password" name="new" autocomplete="new-password" minlength="12" required></label>
      <label>Neues Passwort wiederholen<input type="password" name="repeat" autocomplete="new-password" minlength="12" required></label>
      <button type="submit">Passwort ändern</button>
    </form>
  </section>
</main>
</body>
</html>"""


def _qr_png(text):
    buffer = io.BytesIO()
    qrcode.make(text, box_size=10, border=2).save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def _upload_status():
    """None, wenn keine öffentliche Ablage eingerichtet ist."""
    state = public_status.read()
    targets = state.get("targets") or {}
    if not public_status.enabled() and not targets:
        return None
    error = state.get("error") or {}
    def shown(value):
        return value[:16].replace("T", " ") if value else None
    successes = [t.get("success_at") for t in [state, *targets.values()] if t.get("success_at")]
    own = [{"zoos": ", ".join(t["error"].get("zoos") or []), "message": t["error"]["message"],
            "failed_at": shown(t["error"]["at"])} for t in targets.values() if t.get("error")]
    return {"error": error.get("message"), "failed_at": shown(error.get("at")),
            "success_at": shown(max(successes, default=None)), "targets": own}


def _page(status=200, **context):
    return render_template_string(PAGE, qr=_qr_png(PUBLIC_BASE_URL), url=PUBLIC_BASE_URL,
                                  upload=_upload_status(), **context), status


@app.get("/")
def index():
    return _page()


@app.post("/password")
@limiter.limit("10 per minute")
def password():
    form = request.form
    if form.get("new", "") != form.get("repeat", ""):
        return _page(400, error="Die beiden neuen Passwörter stimmen nicht überein.")
    try:
        change_password(form.get("email", ""), form.get("current", ""), form.get("new", ""))
    except PasswordError as error:
        return _page(error.status, error=str(error))
    except Exception:
        logging.exception("Passwortänderung gescheitert")
        return _page(500, error="Interner Fehler. Das Passwort wurde nicht geändert.")
    return _page(done=True)


@app.get("/status")
def status():
    return {"status": "ok"}


@app.errorhandler(429)
def too_many(_):
    return _page(429, error="Zu viele Versuche. Bitte eine Minute warten.")


@app.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Server"] = "openZooData"
    return response
