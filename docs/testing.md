# Testing

```bash
scripts/test.sh            # everything
scripts/test.sh fast       # migrations, configuration, backup, demo package
scripts/test.sh container  # image and Compose, end to end
scripts/test.sh api        # API tests against a fresh installation
```

| Part | What it does | Duration (about) |
|---|---|---|
| `fast` | runs the server on your machine against a throwaway PostgreSQL | 1 minute |
| `container` | builds the image and starts complete stacks | 3 minutes |
| `api` | runs `tests/` against a new stack with an artificial test zoo | 10 to 15 minutes, mostly waiting for rate limits |

## Requirements

- A running Docker (macOS: `colima start`)
- Python 3.11 or newer
- libmagic (macOS: `brew install libmagic`)
- `pg_dump` 18 for `fast` (macOS: `brew install libpq`)

The script keeps its virtual environment in `~/.cache/openzoodata-test`.

## Isolation

No local `.env` or `tests/.env_test` is used and no existing server is
contacted. Containers, volumes and networks created by a run carry its own name
prefix and are removed afterwards. The image is tagged `openzoodata:test`, so a
running installation stays untouched.

If something fails, container logs are written to `test-logs/`.

## Skipped tests

In the `api` part a skipped test fails the run unless it is listed with a reason
in `tests_deployment/allowed_skips.txt`.

## Test data

`tests_deployment/testzoo/testzoo.sql` is written by hand. All names, texts and
coordinates are invented. Do not replace it with exported data.

## Running `tests/` against your own server

The API tests can still be pointed at any server with `--base-url` and the
variables described in `tests/conftest.py`. **They write and delete data**, so
never use a server with data you want to keep.
