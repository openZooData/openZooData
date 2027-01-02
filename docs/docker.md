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

## Install from a release

No source code and no registry login needed. Pick a version from the
[releases page](https://github.com/openZooData/openZooData/releases) and run, in
an empty directory that will stay (it holds your configuration and backups):

```bash
V=v0.2.0-beta.1
for f in SHA256SUMS compose.yaml setup.sh update.sh env.example; do
    curl -fsSLO "https://github.com/openZooData/openZooData/releases/download/$V/$f"
done
sha256sum -c SHA256SUMS
sh setup.sh admin@example.org http://192.168.1.10:5001
docker compose up -d --wait
```

Images exist for amd64 and arm64.

## Configuration page

`http://<server>:5002` shows the server address as a QR code (scan it in
ZooCreator under settings) and lets a user change their password. Block the port
with your firewall if you do not want it reachable, or change it with
`CONFIG_PORT` in `.env`. It follows `APP_BIND`: behind the bundled HTTPS proxy
it listens on the host only (`ssh -L 5002:127.0.0.1:5002 <server>`), so that
passwords never cross the network unencrypted.

A password changed there no longer matches `ADMIN_PASSWORD` in `.env`, which is
only used to create the first account.

## Update a release installation

```bash
sh update.sh v0.2.0-beta.2
```

It verifies the download, pulls the image, writes a backup, copies it to
`backups/` next to `compose.yaml` (the last three are kept), then starts the new
version. `.env` and `compose.override.yaml` are not touched; put your own changes
there, because `compose.yaml` is replaced.

Migrations cannot be undone, so there is no automatic fallback. If the new
version does not start, the script prints the steps to return to the previous
version with the backup it just made:

```bash
cp compose.yaml.previous compose.yaml
docker compose down
docker volume rm openzoodata_db openzoodata_media openzoodata_sqlite
docker compose up -d --wait
docker compose stop app scheduler
docker compose cp ./backups/<name> scheduler:/data/backup/
docker compose run --rm -T scheduler python tools/restore.py <name>
docker compose up -d --wait
```

With an external database, recreate both databases empty instead of removing the
volumes.

## Install from source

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

## Update a source installation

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

Needs TrueNAS SCALE with a pool selected for Apps. Create a dataset for the
installation, open a shell and run there as root (`sudo -i`):

```bash
cd /mnt/<pool>/<dataset>
```

Then follow *Install from a release*. Port 80 and 443 belong to the TrueNAS web
interface; the default port 5001 does not collide. Installation, update and a
reboot have been verified on TrueNAS; behaviour after a TrueNAS system update has
**not yet been verified**.

## Publishing to a web server

An installation behind a firewall can copy its published zoos to an ordinary
web server. Visitors load everything from there; the installation itself needs
no incoming connection. The web server only has to serve files — no Python and
no database.

| Address | Content |
|---|---|
| `/feed` | list of zoos (JSON) |
| `/feed/<zoo>` | RSS feed |
| `/db/<zoo>` | zoo database (gzip) |
| `/media-bundle/<zoo>` | images (ZIP) |

Everything there can be downloaded **without signing in**. Only publish images
and texts you are allowed to share.

Requirements: SFTP access with password, and Apache with `.htaccess` enabled
(the files needed are uploaded automatically). Use an account that can only
reach the target directory, and one directory per installation.

Add to `.env`:

```sh
PUBLIC_DELIVERY_URL=https://zoo.example.org
PUBLISH_SFTP_HOST=www.example.org
PUBLISH_SFTP_USER=feeds
PUBLISH_SFTP_PASSWORD='secret'
PUBLISH_SFTP_HOSTKEY='ssh-ed25519 AAAA…'
# PUBLISH_SFTP_PORT=22
# PUBLISH_SFTP_DIR=.          directory seen by that account
```

The host key makes sure the password is only sent to your server. Get it with
`ssh-keyscan -p 22 -t ed25519 www.example.org` (copy everything from
`ssh-ed25519` on) and compare it with what your provider shows.

Then `docker compose up -d`. The scheduler checks every 30 seconds and uploads
what changed; after an error it tries again after ten minutes. The
configuration page shows the last result, `docker compose logs scheduler` the
details. To compare every file with the web server immediately:

```sh
docker compose exec scheduler python tools/publish_static.py --all
```

Deactivated and archived zoos are removed from the web server.

### A target per zoo

The `.env` values are the default. In ZooCreator, a super admin or the tenant
admin of a zoo can give it its own target instead: public address (https),
server, port, directory, user and password. ZooCreator shows the fingerprint of
the server key, which you compare with your provider and confirm. The password
is stored encrypted with a key derived from `JWT_SECRET`; if you change that
secret, enter the passwords again. Zoos that share a directory share one zoo
list. When a zoo moves to another target, its files are removed from the old one.

## Settings

See `docker/env.example`.
