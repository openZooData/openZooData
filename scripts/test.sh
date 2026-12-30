#!/usr/bin/env bash
# Führt die Tests aus. Braucht ein laufendes Docker.
#
#   scripts/test.sh              alle Teile
#   scripts/test.sh fast         Migrationen, Konfiguration, Backup, Demo (ca. 1 Minute)
#   scripts/test.sh container    Image und Compose Ende-zu-Ende
#   scripts/test.sh api          API-Tests gegen eine frische Installation
#
# Außerdem nötig: Python 3.11 oder neuer, libmagic, pg_dump 18.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CACHE="${OZD_TEST_CACHE:-$HOME/.cache/openzoodata-test}"
export OZD_TEST_PREFIX="ozdtest$$x"
DB="${OZD_TEST_PREFIX}db"
part="${1:-all}"
case $part in
    all|fast|container|api) ;;
    *) sed -n '2,10p' "$0"; exit 2 ;;
esac

die() { echo "FEHLER: $*" >&2; exit 1; }

# Entfernt alles, was dieser Lauf angelegt hat (erkennbar am Namen).
cleanup() {
    trap - EXIT INT TERM
    docker ps -aq --filter "name=^/$OZD_TEST_PREFIX" | xargs -r docker rm -f -v >/dev/null 2>&1 || true
    docker volume ls -q --filter "name=^$OZD_TEST_PREFIX" | xargs -r docker volume rm >/dev/null 2>&1 || true
    docker network ls -q --filter "name=^$OZD_TEST_PREFIX" | xargs -r docker network rm >/dev/null 2>&1 || true
}

docker info >/dev/null 2>&1 || die "Docker läuft nicht (macOS: colima start)"
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

python=""
for candidate in python3.12 python3.13 python3.11 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
        python=$candidate
        break
    fi
done
[ -n "$python" ] || die "Python 3.11 oder neuer fehlt"
[ -x "$CACHE/venv/bin/python" ] || "$python" -m venv "$CACHE/venv"
"$CACHE/venv/bin/pip" install -q --disable-pip-version-check \
    -r "$REPO/source/requirements.txt" -r "$REPO/tests/requirements-dev.txt"
PATH="$CACHE/venv/bin:$PATH"

failed=()

run_fast() {
    # Homebrew legt libpq nicht in den Pfad.
    [ -d /opt/homebrew/opt/libpq/bin ] && PATH="$PATH:/opt/homebrew/opt/libpq/bin"
    command -v pg_dump >/dev/null && [ "$(pg_dump --version | sed -E 's/.* ([0-9]+)\..*/\1/')" -ge 18 ] \
        || die "pg_dump 18 fehlt (macOS: brew install libpq)"
    local password port
    password=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
    docker run -d --name "$DB" -e POSTGRES_PASSWORD="$password" -p 127.0.0.1::5432 postgres:18 >/dev/null
    for _ in $(seq 60); do
        docker exec "$DB" pg_isready -h 127.0.0.1 -q && break
        sleep 1
    done
    port=$(docker port "$DB" 5432/tcp | head -1 | sed 's/.*://')
    (cd "$REPO" && OZD_TEST_PG_ADMIN="host=127.0.0.1 port=$port user=postgres password=$password" OZD_TEST_DOCKER= \
        python -m pytest tests_deployment -q -p no:cacheprovider --ignore=tests_deployment/test_container.py \
            --ignore=tests_deployment/test_update.py)
}

run_container() {
    # Im Home-Verzeichnis, weil Colima nur dieses in Container einbinden kann.
    (cd "$REPO" && OZD_TEST_DOCKER=1 python -m pytest tests_deployment/test_container.py tests_deployment/test_update.py -q -rs \
        -p no:cacheprovider --basetemp="$CACHE/tmp")
}

run_api() {
    python "$REPO/tests_deployment/run_api_tests.py"
}

for name in fast container api; do
    if [ "$part" = all ] || [ "$part" = "$name" ]; then
        echo "=== $name ==="
        "run_$name" || failed+=("$name")
    fi
done
rm -rf "$CACHE/tmp"

if [ ${#failed[@]} -gt 0 ]; then
    echo "Fehlgeschlagen: ${failed[*]}"
    exit 1
fi
echo "Alle ausgeführten Tests erfolgreich."
