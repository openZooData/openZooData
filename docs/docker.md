# Running OpenZooData with Docker

One `docker/compose.yaml` starts the server, a scheduler, Redis and, optionally,
PostgreSQL 18 and a TLS proxy.

| Service | Purpose |
|---|---|
| `init` | Runs before every start: checks configuration, applies migrations, creates the first admin |
| `app` | The API server |
| `scheduler` | Translation check (needs an OpenAI key), daily feedback aggregation and backup |
| `redis` | Rate limit storage |
| `db` | PostgreSQL, profile `db` |
| `caddy` | HTTPS, profile `tls` |

Requirements: Docker with Compose 2.23 or newer.

## Install

```bash
cd docker
./setup.sh admin@example.org http://192.168.1.10:5001
docker compose up -d --build
```

`setup.sh` writes `docker/.env` with random secrets. Log in with the e-mail
address you passed and the password in `ADMIN_PASSWORD`. Keep the file private.

The second argument is the address under which clients reach the server. It is
written into feed links.

## HTTPS

```bash
./setup.sh admin@example.org https://zoo.intern --tls internal
```

| `--tls` | Certificate |
|---|---|
| `internal` | Caddy's own certificate authority, works without internet access |
| `public` | Let's Encrypt; the name must resolve publicly and ports 80/443 must be reachable |
| `files` | Your files `docker/certs/cert.pem` and `docker/certs/key.pem` |

With `internal`, install the root certificate on every device and, on iOS, also
enable full trust for it:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .
```

If ports 80 or 443 are taken (common on NAS systems), set `HTTP_PORT` and
`HTTPS_PORT` in `.env` and include the port in `PUBLIC_BASE_URL`.

With TLS only Caddy is reachable from outside and `TRUSTED_PROXIES=1` is set. If
you put your own reverse proxy in front instead, set `TRUSTED_PROXIES` to the
number of proxies. Leave it at `0` without a proxy, otherwise clients can forge
their address and bypass rate limits.

## Behind a firewall

The server needs no inbound access from the internet. Reach it over your VPN.
Outbound access is only used for Wikidata lookups and, if configured, OpenAI and
SMTP.

## External database server

Create two PostgreSQL 18 databases, each owned by its role (no superuser needed).
The auth database uses the `citext` extension. Then in `.env`, remove `db` from
`COMPOSE_PROFILES` and set `PG_HOST`, `PG_PORT`, `PG_USER`, `PG_PASSWORD`,
`PG_NAME` and the same `AUTH_*` variables.

A database that already contains tables but no migration record is never changed.
To take over an existing installation, make a backup first, then once:

```bash
docker compose run --rm init python tools/migrate.py adopt
```

It compares the structure and aborts with a list of differences if they do not
match. Media files must be copied into the `media` volume separately.

## Update

```bash
docker compose exec scheduler python tools/backup.py
git pull
docker compose up -d --build
```

Pending migrations run in `init`. If one fails it is rolled back and the server
does not start.

## Backup and restore

The scheduler writes a backup every day at `DAILY_AT` (both databases, media,
published files) into the `backup` volume and keeps `BACKUP_KEEP` of them.

**The backup lives on the same machine. Copy it elsewhere:**

```bash
docker compose cp scheduler:/data/backup ./backup-copy
```

Also keep a copy of `.env`.

Restore into a new, empty installation:

```bash
docker compose up -d
docker compose stop app scheduler
docker compose cp ./backup-copy/<name> scheduler:/data/backup/
docker compose run --rm scheduler python tools/restore.py <name>
docker compose up -d
```

Running `restore.py` without a name lists the backups. An installation that
already contains zoos is not overwritten.

## TrueNAS

The steps above are meant to run in a shell on a system with Docker. They have
**not yet been verified on TrueNAS**. Use new, empty databases for a first test
(the bundled `db` profile) and check that the ports are free.

## Settings

See `docker/env.example`.
