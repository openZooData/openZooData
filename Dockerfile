# syntax=docker/dockerfile:1
FROM python:3.12-slim

# libmagic für Upload-Prüfung, pg_dump/pg_restore 18 für Backup und Wiederherstellung
RUN apt-get update \
 && apt-get install -y --no-install-recommends libmagic1 postgresql-common ca-certificates \
 && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
 && apt-get install -y --no-install-recommends postgresql-client-18 \
 && rm -rf /var/lib/apt/lists/*

RUN useradd --uid 10001 --create-home ozd \
 && mkdir -p /data/media /data/sqlite /data/backup \
 && chown -R ozd:ozd /data

WORKDIR /app/source
COPY --chmod=u=rwX,go=rX source/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chmod=u=rwX,go=rX source/ /app/source/
COPY --chmod=u=rw,go=r LICENSE /app/

ENV STORAGE_DIR=/data/media \
    SQLITE_DIR=/data/sqlite \
    BACKUP_DIR=/data/backup \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER ozd
EXPOSE 5001

# Das Zeitlimit liegt über dem des Exports (300 s).
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:5001 --workers ${GUNICORN_WORKERS:-2} --timeout ${GUNICORN_TIMEOUT:-330} --access-logfile - app:app"]
