#!/bin/sh
# Erzeugt docker/.env mit zufälligen Geheimnissen.
#
#   ./setup.sh admin@example.org http://192.168.1.10:5001
#   ./setup.sh admin@example.org https://zoo.intern --tls internal
#   ./setup.sh admin@example.org https://zoo.example.org --tls public
set -eu

usage() { sed -n '2,7p' "$0"; exit 2; }
[ $# -ge 2 ] || usage
email=$1
url=${2%/}
tls=""
if [ $# -ge 3 ]; then
    [ "$3" = "--tls" ] && [ $# -eq 4 ] || usage
    tls=$4
fi

target="$(cd "$(dirname "$0")" && pwd)/.env"
if [ -e "$target" ]; then
    echo "FEHLER: $target existiert bereits und wird nicht überschrieben." >&2
    exit 1
fi

secret() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }

umask 077
{
    echo "PUBLIC_BASE_URL=$url"
    echo "ADMIN_EMAIL=$email"
    echo "ADMIN_PASSWORD=$(secret 12)"
    echo "PG_PASSWORD=$(secret 24)"
    echo "AUTH_PASSWORD=$(secret 24)"
    echo "DB_ADMIN_PASSWORD=$(secret 24)"
    echo "JWT_SECRET=$(secret 32)"
    echo "HEALTH_CHECK_KEY=$(secret 32)"
    if [ -z "$tls" ]; then
        echo "COMPOSE_PROFILES=db"
    else
        domain=${url#*://}
        domain=${domain%%[:/]*}
        echo "COMPOSE_PROFILES=db,tls"
        echo "OZD_DOMAIN=$domain"
        case $tls in
            internal) echo "TLS_DIRECTIVE=tls internal" ;;
            public)   echo "TLS_DIRECTIVE=" ;;
            files)    echo "TLS_DIRECTIVE=tls /certs/cert.pem /certs/key.pem" ;;
            *) echo "Unbekannte TLS-Art: $tls (internal, public, files)" >&2; rm -f "$target"; exit 2 ;;
        esac
        # Nur Caddy ist von außen erreichbar; er ist der eine vertrauenswürdige Proxy.
        echo "APP_BIND=127.0.0.1"
        echo "TRUSTED_PROXIES=1"
    fi
} > "$target"

echo "Geschrieben: $target"
echo "Das Admin-Passwort steht dort unter ADMIN_PASSWORD. Für externe Datenbanken"
echo "PG_* und AUTH_* ergänzen und 'db' aus COMPOSE_PROFILES entfernen."
