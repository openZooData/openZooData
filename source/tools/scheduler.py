#!/usr/bin/env python3
"""
tools/scheduler.py — geplante Läufe der Container-Installation.

- Übersetzungsprüfung alle 10 Minuten, nur mit OPENAI_API_KEY_1
- Übertragung auf die öffentliche Ablage alle 30 Sekunden, nur mit PUBLISH_SFTP_HOST
- Feedback-Auswertung, Kürzen alter IP-Adressen und Backup täglich um DAILY_AT (Vorgabe 03:00, Zeitzone TZ)

Fehlt beim Start eine Sicherung aus den letzten 24 Stunden, läuft der
Tageslauf sofort.
"""

import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

import backup  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [scheduler] %(message)s",
                    stream=sys.stdout)

DAILY_JOBS = ("feedback_aggregate.py", "audit_anonymize_ips.py", "backup.py")


def run(script: str) -> bool:
    """Startet ein Werkzeug; ein Fehler beendet den Scheduler nicht."""
    logging.info("Starte %s", script)
    result = subprocess.run([sys.executable, str(TOOLS / script)])
    if result.returncode != 0:
        logging.error("%s endete mit Status %s", script, result.returncode)
    return result.returncode == 0


def check_translations() -> None:
    if os.environ.get("OPENAI_API_KEY_1"):
        run("check_translations_cron.py")


def publish_public() -> None:
    """Ohne Startmeldung: Meist gibt es nichts zu tun."""
    if os.environ.get("PUBLISH_SFTP_HOST"):
        subprocess.run([sys.executable, str(TOOLS / "publish_static.py")])


def publish_loop() -> None:
    while True:
        publish_public()
        time.sleep(30)


def daily() -> None:
    for script in DAILY_JOBS:
        run(script)


def next_daily(now: datetime, at: str) -> datetime:
    hour, minute = (int(part) for part in at.split(":"))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if candidate > now else candidate + timedelta(days=1)


def daily_is_overdue(now: datetime) -> bool:
    newest = backup.newest_backup()
    return newest is None or now.timestamp() - newest.stat().st_mtime > 24 * 3600


def translation_loop(interval: int) -> None:
    while True:
        check_translations()
        time.sleep(interval)


def main() -> None:
    at = os.environ.get("DAILY_AT") or "03:00"
    interval = int(os.environ.get("TRANSLATION_INTERVAL_SECONDS") or 600)
    if not os.environ.get("OPENAI_API_KEY_1"):
        logging.info("Kein OPENAI_API_KEY_1: keine Übersetzungsprüfung")
    threading.Thread(target=translation_loop, args=(interval,), daemon=True).start()
    threading.Thread(target=publish_loop, daemon=True).start()

    if daily_is_overdue(datetime.now()):
        daily()
    due = next_daily(datetime.now(), at)
    logging.info("Nächster Tageslauf: %s", due.isoformat(timespec="minutes"))
    while True:
        time.sleep(30)
        if datetime.now() >= due:
            daily()
            due = next_daily(datetime.now(), at)


if __name__ == "__main__":
    main()
