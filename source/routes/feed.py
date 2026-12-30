"""
routes/feed.py
--------------
Öffentlicher RSS-Feed-Endpoint für Zoo-Daten.

GET /feed/<zoo>  — kein API-Key nötig, öffentlich zugänglich.
GET /feed        — Liste aller Zoos auf diesem Server.

Der Feed folgt RSS 2.0 mit einem zoo:-Namespace und verwendet das
<enclosure>-Element (analog zu Podcast-Feeds) um auf die SQLite-Datei
zu verweisen.

Namespace: https://zooguide.app/rss/1.0
"""

import os
import logging
from datetime import datetime, timezone
from flask import Blueprint, Response, request, jsonify
from helpers.coordinates import is_valid_slug
from helpers.feed_xml import ZOO_COLUMNS, build_feed, zoo_list
from db import get_pg_connection
from extensions import limiter

feed_bp = Blueprint("feed", __name__)

# PUBLIC_BASE_URL aus .env — verhindert Host-Header-Poisoning in Feed-Links.
# Beispiel: PUBLIC_BASE_URL=https://api.zooguide.app
_PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
if not _PUBLIC_BASE_URL:
    raise RuntimeError(
        "PUBLIC_BASE_URL fehlt in .env. "
        "Beispiel: PUBLIC_BASE_URL=https://api.zooguide.app"
    )


@feed_bp.route("/feed/<zoo>", methods=["GET"])
@limiter.limit("30 per minute")
def get_feed(zoo):
    """Öffentlicher RSS-Feed für einen Zoo. Kein API-Key erforderlich."""
    if not is_valid_slug(zoo):
        return jsonify({"error": "Invalid zoo identifier"}), 400

    pg = None
    try:
        pg = get_pg_connection()

        with pg.cursor() as cur:
            cur.execute(f"""
                SELECT {ZOO_COLUMNS}
                FROM zoo.zoos
                WHERE slug = %s AND is_active = TRUE
            """, (zoo,))
            zoo_row = cur.fetchone()

        if not zoo_row:
            return jsonify({"error": "Zoo not found"}), 404

        item_rows = []
        try:
            with pg.cursor() as cur:
                cur.execute("""
                    SELECT version, file_size, exported_at, changelog
                    FROM zoo.zoo_exports
                    WHERE zoo_slug = %s
                    ORDER BY version DESC
                    LIMIT 5
                """, (zoo,))
                item_rows = cur.fetchall()
        except Exception:
            pass  # zoo_exports existiert noch nicht

        if not item_rows:
            item_rows = [(zoo_row[7], None, datetime.now(timezone.utc), None)]

    except Exception:
        logging.exception(f"Feed-Fehler für {zoo}")
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if pg:
            pg.close()

    xml = build_feed(zoo_row, item_rows, _PUBLIC_BASE_URL)

    return Response(
        xml,
        status=200,
        mimetype="application/rss+xml",
        headers={
            "Content-Type":  "application/rss+xml; charset=utf-8",
            "Cache-Control": "public, max-age=300",
            "X-Zoo-Version": str(zoo_row[7]),
            "Access-Control-Allow-Origin": "*",
        }
    )


@feed_bp.route("/feed", methods=["GET"])
@limiter.limit("10 per minute")
def list_feeds():
    """Listet alle öffentlichen Zoo-Feeds dieses Servers."""
    pg = None
    try:
        pg = get_pg_connection()
        with pg.cursor() as cur:
            cur.execute("""
                SELECT slug, name, data_version
                FROM zoo.zoos
                WHERE is_active = TRUE
                ORDER BY name
            """)
            zoos = cur.fetchall()
    except Exception:
        logging.exception("Fehler bei Feed-Liste")
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if pg:
            pg.close()

    result = zoo_list(zoos, _PUBLIC_BASE_URL)
    resp = jsonify(result)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp, 200
