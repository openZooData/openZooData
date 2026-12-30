#!/bin/sh
# Bringt eine Installation aus einem Release auf eine neuere Version.
#
#   sh update.sh v0.2.0
#
# Ablauf: Dateien laden und prüfen, Image laden, sichern, ersetzen, starten.
# Scheitert ein Schritt vor dem Ersetzen, bleibt die Installation unverändert.
set -eu

die() { echo "FEHLER: $*" >&2; exit 1; }

checksums() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum -c SHA256SUMS
    else shasum -a 256 -c SHA256SUMS; fi
}

# Gibt -1, 0 oder 1 aus; eine Version mit Zusatz liegt vor der ohne.
compare() {
    awk -v a="${1#v}" -v b="${2#v}" '
    function cmp(x, y) {
        if (x ~ /^[0-9]+$/ && y ~ /^[0-9]+$/) { x += 0; y += 0 } else { x = x ""; y = y "" }
        return x < y ? -1 : (x > y ? 1 : 0)
    }
    function parts(v, core, pre,   i) {
        i = index(v, "-")
        split(i ? substr(v, 1, i - 1) : v, core, ".")
        return i ? split(substr(v, i + 1), pre, ".") : 0
    }
    BEGIN {
        na = parts(a, ca, pa); nb = parts(b, cb, pb)
        for (i = 1; i <= 3; i++) if (r = cmp(ca[i], cb[i])) { print r; exit }
        if (!na || !nb) { print (na ? -1 : (nb ? 1 : 0)); exit }
        for (i = 1; i <= na && i <= nb; i++) if (r = cmp(pa[i], pb[i])) { print r; exit }
        print cmp(na, nb)
    }'
}

rollback_help() {
    project=${COMPOSE_PROJECT_NAME:-openzoodata}
    cat >&2 <<HELP

Die Sicherung vor der Aktualisierung liegt in backups/$1.
Zurück zur vorigen Version (mitgelieferte Datenbank):

  cp compose.yaml.previous compose.yaml
  docker compose down
  docker volume rm ${project}_db ${project}_media ${project}_sqlite
  docker compose up -d --wait
  docker compose stop app scheduler
  docker compose cp ./backups/$1 scheduler:/data/backup/
  docker compose run --rm -T scheduler python tools/restore.py $1
  docker compose up -d --wait

Bei externer Datenbank statt der Volumes beide Datenbanken leer neu anlegen.
HELP
}

main() {
    [ $# -eq 1 ] || die "Aufruf: sh update.sh <Version>"
    version=$1
    echo "$version" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$' \
        || die "$version ist keine Version der Form vX.Y.Z"
    cd "$(dirname "$0")"
    [ -f compose.yaml ] && [ -f .env ] || die "Hier ist keine Installation (compose.yaml und .env fehlen)"
    current=$(sed -n 's/^  image: .*openzoodata:\(v[^ ]*\)$/\1/p' compose.yaml)
    [ -n "$current" ] || die "Die installierte Version steht nicht in compose.yaml"
    case $(compare "$version" "$current") in
        0)  die "$version ist bereits installiert" ;;
        -1) die "$version ist älter als $current. Zurück geht es nur über die Wiederherstellung einer Sicherung (docs/docker.md)" ;;
    esac

    url=${OZD_RELEASE_URL:-https://github.com/openZooData/openZooData/releases/download}/$version
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    echo "Lade $version ..."
    for file in SHA256SUMS compose.yaml setup.sh update.sh env.example; do
        curl -fsSL -o "$work/$file" "$url/$file" || die "$file von $version nicht verfügbar"
    done
    (cd "$work" && checksums >/dev/null) || die "Prüfsummen passen nicht"
    image=$(sed -n 's/^  image: \(.*openzoodata:v[^ ]*\)$/\1/p' "$work/compose.yaml")
    [ -n "$image" ] || die "compose.yaml von $version nennt kein Image"
    docker pull "$image" || die "Image $image kann nicht geladen werden"

    echo "Sichere ..."
    output=$(docker compose exec -T scheduler python tools/backup.py) \
        || die "Sicherung gescheitert (läuft die Installation?)"
    name=$(echo "$output" | sed -n 's|^Sicherung erstellt: .*/||p')
    [ -n "$name" ] || die "Sicherung gescheitert"
    mkdir -p backups && chmod 700 backups || die "Ordner backups nicht anlegbar"
    docker compose cp "scheduler:/data/backup/$name" "backups/$name" \
        || die "Sicherung konnte nicht kopiert werden"
    for file in zoo.dump auth.dump media.tar.gz sqlite.tar.gz; do
        [ -s "backups/$name/$file" ] || die "Kopie der Sicherung ist unvollständig ($file)"
    done

    cp compose.yaml compose.yaml.previous
    # mv ersetzt auch dieses laufende Skript gefahrlos.
    for file in compose.yaml setup.sh env.example update.sh; do
        cp "$work/$file" "$file.new" && mv "$file.new" "$file"
    done

    echo "Starte $version ..."
    if ! docker compose up -d --wait --wait-timeout 600; then
        rollback_help "$name"
        die "$version startet nicht"
    fi
    # Die drei letzten Kopien bleiben.
    ls -1d backups/*/ | sort -r | tail -n +4 | xargs -r rm -rf
    echo "FERTIG: $current -> $version (Sicherung: backups/$name)"
}

main "$@"
