import os
from flask import Blueprint, jsonify, request, send_file, Response
from helpers.auth_utils import require_app_token
from helpers.coordinates import is_valid_slug
from helpers.paths import SQLITE_DIR
from db import get_pg_connection
from extensions import limiter

sqlite_bp = Blueprint("sqlite", __name__)


@sqlite_bp.route("/db/<zoo>", methods=["GET"])
@limiter.limit("10 per minute")
def get_sqlite(zoo):
    device_id, err = require_app_token()
    if err: return err

    if not is_valid_slug(zoo):
        return jsonify({"error": "Invalid zoo identifier"}), 400

    sqlite_path = os.path.join(SQLITE_DIR, f"{zoo}.sqlite.gz")
    if not os.path.isfile(sqlite_path):
        return jsonify({"error": "Not found"}), 404

    pg = None
    try:
        pg = get_pg_connection()
        with pg.cursor() as cur:
            cur.execute(
                "SELECT data_version FROM zoo.zoos WHERE slug = %s AND is_active = TRUE",
                (zoo,)
            )
            row = cur.fetchone()
    finally:
        if pg:
            pg.close()

    # Deaktivierte Zoos werden nicht ausgeliefert.
    if not row:
        return jsonify({"error": "Not found"}), 404
    current_version = str(row[0]) if row[0] is not None else None

    if current_version:
        client_etag = request.headers.get("If-None-Match", "").strip('"')
        if client_etag == current_version:
            return Response(status=304)

    response = send_file(
        sqlite_path,
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=f"{zoo}.sqlite.gz"
    )

    if current_version:
        response.headers["ETag"] = f'"{current_version}"'
        response.headers["Cache-Control"] = "no-cache"

    return response
