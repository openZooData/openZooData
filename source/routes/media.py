import os
import uuid
import logging
import psycopg2.extras
from mimetypes import guess_type
from flask import Blueprint, jsonify, request, send_file

from helpers.authz import require_zoo_access
from helpers.audit import log_action
from routes.admin_routes.helpers import _can_manage_zoo
from db import get_pg_connection
from extensions import limiter
from storage import storage, STORAGE_DIR

media_bp = Blueprint("media", __name__)

# Fix 3: SVG entfernt — kann <script> enthalten (Stored XSS)
# Erlaubte Bildformate und die Endung, unter der sie gespeichert werden.
MIME_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
ALLOWED_MIME_TYPES = set(MIME_EXTENSIONS)
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

# entity_type Whitelist — verhindert beliebige Strings im URL-Parameter.
# Tabellennamen werden nur aus dieser Map bezogen (sicher für f-string).
ENTITY_TABLE_MAP = {
    "zoo":               "zoos",
    "species":           "species",
    "enclosure":         "enclosures",
    "enclosure_species": "enclosure_species",
    "house":             "houses",
    "location":          "locations",
    "domain":            "domains",
}


@media_bp.route("/api/v1/files/<path:storage_path>", methods=["GET"])
@limiter.limit("900 per minute")
def serve_file(storage_path):
    # Fix 1: Zoo aus Pfad-Segment ableiten — kein ?zoo= Parameter nötig.
    # storage_path hat das Format "<zoo>/<entity_type>/<filename>".
    # Erstes Segment IS der Zoo → für Auth und Traversal-Schutz verwenden.
    from helpers.authz import require_authenticated
    user_id, err = require_authenticated()
    if err: return err

    full_path    = storage.full_path(storage_path)
    real_storage = os.path.realpath(STORAGE_DIR)
    real_full    = os.path.realpath(full_path)
    if os.path.commonpath([real_full, real_storage]) != real_storage:
        return jsonify({"error": "Unauthorized"}), 403
    if not os.path.isfile(real_full):
        return jsonify({"error": "Not found"}), 404
    mimetype, _ = guess_type(real_full)
    return send_file(real_full, mimetype=mimetype or "application/octet-stream")


@media_bp.route("/api/v1/media/<entity_type>/<int:entity_id>", methods=["GET"])
@limiter.limit("60 per minute")
def list_media(entity_type, entity_id):
    if entity_type not in ENTITY_TABLE_MAP:
        return jsonify({"error": "Invalid entity_type"}), 400

    if entity_type == "species":
        from helpers.authz import require_authenticated
        user_id, err = require_authenticated()
        if err: return err
    else:
        zoo = request.args.get("zoo", "")
        user_id, err = require_zoo_access(zoo, 'read')
        if err: return err

    conn = None
    try:
        conn = get_pg_connection()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Fix 3: Zoo-Filter für zoo-gebundene Entities.
            # species ist global (kein zoo_id) → kein Filter nötig.
            # Alle anderen Entities sind zoo-spezifisch → an Zoo binden.
            if entity_type == "species":
                cur.execute("""
                    SELECT id, filename, storage_path, mime_type, file_size,
                           sort_order, label, uploaded_at
                    FROM zoo.media
                    WHERE entity_type = %s AND entity_id = %s
                    ORDER BY sort_order, uploaded_at
                """, (entity_type, entity_id))
            else:
                cur.execute("""
                    SELECT m.id, m.filename, m.storage_path, m.mime_type, m.file_size,
                           m.sort_order, m.label, m.uploaded_at
                    FROM zoo.media m
                    JOIN zoo.zoos z ON z.id = m.zoo_id
                    WHERE m.entity_type = %s
                      AND m.entity_id   = %s
                      AND z.slug        = %s
                    ORDER BY m.sort_order, m.uploaded_at
                """, (entity_type, entity_id, zoo))
            rows = cur.fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["url"]         = storage.url(item.pop("storage_path") + item["filename"])
            item["uploaded_at"] = item["uploaded_at"].isoformat() if item["uploaded_at"] else None
            result.append(item)
        return jsonify(result), 200
    except Exception:
        logging.exception("Exception in GET /api/v1/media")
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if conn:
            conn.close()


@media_bp.route("/api/v1/media/<entity_type>/<int:entity_id>", methods=["POST"])
@limiter.limit("20 per minute")
def upload_media(entity_type, entity_id):
    # entity_type Whitelist
    if entity_type not in ENTITY_TABLE_MAP:
        return jsonify({"error": "Invalid entity_type"}), 400

    zoo = request.form.get("zoo")
    if not zoo:
        return jsonify({"error": "Missing zoo parameter"}), 400

    user_id, err = require_zoo_access(zoo, 'write')
    if err: return err

    if "file" not in request.files or not request.files["file"].filename:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["file"]

    file.seek(0, 2)
    file_size = file.tell()
    file.seek(0)
    if file_size > MAX_FILE_SIZE:
        return jsonify({"error": "File too large (max 10 MB)"}), 413

    # MIME-Prüfung via python-magic (liest echte Datei-Bytes, nicht den Header)
    mime_type = file.mimetype
    try:
        import magic
        header = file.read(2048)
        file.seek(0)
        mime_type = magic.from_buffer(header, mime=True)
    except ImportError:
        # Fix 10: fail-closed — Upload ablehnen wenn libmagic fehlt.
        # Verhindert dass ein Client den Content-Type fälscht.
        logging.error(
            "python-magic nicht verfügbar — Upload abgelehnt. "
            "`pip install python-magic` und `apt install libmagic1` ausführen."
        )
        return jsonify({"error": "Server configuration error — upload temporarily unavailable"}), 500

    if mime_type not in ALLOWED_MIME_TYPES:
        return jsonify({"error": "Invalid file type"}), 400

    # Aus dem geprüften Inhalt, nicht aus dem Dateinamen des Clients.
    ext           = MIME_EXTENSIONS[mime_type]
    safe_filename = f"{uuid.uuid4().hex}{ext}"
    label         = request.form.get("label")
    sort_order    = int(request.form.get("sort_order", 0) or 0)
    wikidata_id   = request.form.get("wikidata_id")

    conn          = None
    storage_path  = None
    full_rel_path = None
    try:
        conn = get_pg_connection()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:

            # Zoo-ID ermitteln
            cur.execute("SELECT id FROM zoo.zoos WHERE slug = %s", (zoo,))
            zoo_row = cur.fetchone()
            if not zoo_row:
                return jsonify({"error": "Zoo not found"}), 404
            zoo_id = zoo_row["id"]

            # Fix 4 (erweitert): Entity muss existieren UND zum autorisierten Zoo gehören.
            # species: global → nur Existenz prüfen.
            # enclosure_species: hat keine zoo_id → Zoo via enclosures JOIN prüfen.
            # Alle anderen: haben zoo_id direkt.
            table = ENTITY_TABLE_MAP[entity_type]
            if entity_type == "zoo":
                # Zoo-Bilder gehören zu den Stammdaten; zoos hat keine zoo_id.
                if entity_id != zoo_id:
                    return jsonify({"error": "zoo not found or not in this zoo"}), 404
                if not _can_manage_zoo(user_id, zoo_id):
                    return jsonify({"error": "Unauthorized"}), 403
                cur.execute("SELECT id FROM zoo.zoos WHERE id = %s", (entity_id,))
            elif entity_type == "species":
                cur.execute(f"SELECT id FROM {table} WHERE id = %s", (entity_id,))
            elif entity_type == "enclosure_species":
                cur.execute("""
                    SELECT id FROM zoo.enclosure_species
                    WHERE id = %s AND zoo_id = %s
                """, (entity_id, zoo_id))
            else:
                cur.execute(
                    f"SELECT id FROM {table} WHERE id = %s AND zoo_id = %s",
                    (entity_id, zoo_id)
                )
            if not cur.fetchone():
                return jsonify({"error": f"{entity_type} not found or not in this zoo"}), 404

            # Erst jetzt Datei speichern — verhindert verwaiste Dateien bei
            # nicht-existenten Entities.
            # storage.save() liefert den vollen relativen Pfad (Ordner + Datei).
            # Konvention in der DB: storage_path = Ordner (endet auf '/'),
            # filename separat. Daher den vollen Pfad wieder aufteilen.
            full_rel_path = storage.save(zoo, entity_type, safe_filename, file)
            actual_size   = os.path.getsize(storage.full_path(full_rel_path))
            storage_path  = os.path.dirname(full_rel_path) + "/"   # "zoo/typ/" 

            cur.execute("""
                INSERT INTO zoo.media
                    (entity_type, entity_id, wikidata_id, filename, storage_path,
                     mime_type, file_size, sort_order, label, uploaded_by, zoo_id)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                entity_type, entity_id, wikidata_id, safe_filename, storage_path,
                mime_type, actual_size, sort_order, label,
                str(user_id), zoo_id
            ))
            new_id = cur.fetchone()["id"]

            # Geländeplan: dem Zoo zuordnen und den bisherigen entfernen.
            replaced = None
            if entity_type == "zoo" and label == "map_overlay":
                cur.execute("""
                    SELECT m.id, m.storage_path || m.filename AS path
                    FROM zoo.zoos z
                    JOIN zoo.media m ON m.id = z.map_overlay_1_id
                    WHERE z.id = %s
                    FOR UPDATE OF z
                """, (zoo_id,))
                replaced = cur.fetchone()
                cur.execute("UPDATE zoo.zoos SET map_overlay_1_id = %s WHERE id = %s",
                            (new_id, zoo_id))
                if replaced:
                    cur.execute("DELETE FROM zoo.media WHERE id = %s", (replaced["id"],))

            # Auto-Link: media_id direkt auf der Entity-Tabelle setzen,
            # damit kein separater PUT nötig ist.
            # species + enclosure_species: bereits weiter oben erledigt.
            # zoo: mehrere spezifische Felder (icon + 5 overlays) → kein Auto-Link.
            # location + domain: label='icon' → icon_media_id, sonst image_media_id.
            _LINK = {
                "house":     ("zoo.houses",
                              "icon_media_id" if label == "icon" else "image_media_id"),
                "enclosure": ("zoo.enclosures",
                              "icon_media_id" if label == "icon" else "image_media_id"),
                "location":  ("zoo.locations",
                              "icon_media_id" if label == "icon" else "image_media_id"),
                "domain":    ("zoo.domains",
                              "icon_media_id" if label == "icon" else "image_media_id"),
            }
            if entity_type in _LINK:
                _tbl, _col = _LINK[entity_type]
                cur.execute(
                    f"UPDATE {_tbl} SET {_col} = %s WHERE id = %s",
                    (new_id, entity_id)
                )

        # media_version wird NICHT mehr hier erhoeht.
        # Einzige Quelle der Wahrheit: writer.py (Manifest-Hash beim Export).

        conn.commit()
        # Erst nach dem Commit, damit bei einem Fehler der alte Plan bleibt.
        if replaced:
            try:
                storage.delete(replaced["path"])
            except Exception:
                logging.exception("Alter Geländeplan nicht gelöscht")
        log_action("media_uploaded", actor_user_id=user_id,
                   zoo_id=zoo_id, target_type=entity_type, target_id=entity_id,
                   details={"media_id": new_id, "filename": safe_filename,
                             "mime_type": mime_type, "label": label})
        return jsonify({"id": new_id,
                        "url": storage.url(storage_path + safe_filename),
                        "message": "Uploaded"}), 201

    except Exception:
        logging.exception("Exception in POST /api/v1/media")
        # full_rel_path ist der vollständige Pfad zur Datei (für delete).
        # None wenn der Fehler vor storage.save() auftrat.
        if full_rel_path:
            try:
                storage.delete(full_rel_path)
            except Exception:
                pass
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if conn:
            conn.close()


@media_bp.route("/api/v1/media/<int:media_id>", methods=["DELETE"])
@limiter.limit("20 per minute")
def delete_media(media_id):
    zoo = request.args.get("zoo")
    if not zoo:
        return jsonify({"error": "Missing zoo parameter"}), 400

    user_id, err = require_zoo_access(zoo, 'write')
    if err: return err

    conn = None
    try:
        conn = get_pg_connection()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""
                SELECT m.storage_path, m.filename, m.zoo_id, m.entity_type, z.slug AS zoo_slug
                FROM zoo.media m
                LEFT JOIN zoo.zoos z ON z.id = m.zoo_id
                WHERE m.id = %s
            """, (media_id,))
            row = cur.fetchone()

            if not row:
                return jsonify({"error": "Not found"}), 404
            if row["zoo_slug"] != zoo:
                return jsonify({"error": "Unauthorized"}), 403
            if row["entity_type"] == "zoo" and not _can_manage_zoo(user_id, row["zoo_id"]):
                return jsonify({"error": "Unauthorized"}), 403

            storage.delete(row["storage_path"] + row["filename"])
            cur.execute("DELETE FROM zoo.media WHERE id = %s", (media_id,))
        # media_version wird NICHT mehr hier erhoeht.
        # Einzige Quelle der Wahrheit: writer.py (Manifest-Hash beim Export).

        conn.commit()
        log_action("media_deleted", actor_user_id=user_id,
                   zoo_id=row["zoo_id"], target_type="media", target_id=media_id,
                   details={"zoo": zoo, "storage_path": row["storage_path"]})
        return jsonify({"message": "Deleted"}), 200

    except Exception:
        logging.exception("Exception in DELETE /api/v1/media")
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
        return jsonify({"error": "Internal server error"}), 500
    finally:
        if conn:
            conn.close()
