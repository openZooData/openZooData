"""Specs: openzoodata/static-delivery."""

import gzip
import io
import json
import sqlite3
import time
import xml.etree.ElementTree as ElementTree
import zipfile

import pytest
import requests

from server import create_admin, running
from sftp_server import PASSWORD, SftpServer
from test_demo import fill

NS = "{https://zooguide.app/rss/1.0}"


@pytest.fixture
def sftp(tmp_path):
    root = tmp_path / "ablage"
    root.mkdir()
    server = SftpServer(root)
    server.path = root
    yield server
    server.close()


def add_zoo(installation, slug="demo", name="Demozoo"):
    """Ein veröffentlichter Zoo, ohne den Export selbst zu brauchen."""
    installation.query("zoo", "INSERT INTO zoo.zoos (slug, name, data_version, media_version) "
                              "VALUES (%s, %s, 3, 1)", (slug, name))
    folder = installation.root / "sqlite"
    folder.mkdir(exist_ok=True)
    (folder / f"{slug}.sqlite.gz").write_bytes(gzip.compress(slug.encode() * 100))
    (folder / f"{slug}_media_v1.zip").write_bytes(b"zip " + slug.encode())


def publish(installation, sftp, *args, env=None):
    return installation.run("tools/publish_static.py", *args, env={**sftp.env(), **(env or {})}, check=False)


def state(installation):
    return json.loads((installation.root / "sqlite/.public-upload.json").read_text())


def index(sftp):
    return [z["slug"] for z in json.loads((sftp.path / "feed/index.json").read_text())]


def test_published_zoo_can_be_loaded_without_a_token(migrated, sftp):
    """Vom Veröffentlichen bis zum Abruf, so wie ZooMap liest."""
    fill(migrated)
    with running(migrated) as server:
        published = requests.post(f"{server.url}/api/v1/zoos/demo/publish",
                                  headers=server.admin_headers(), timeout=60)
        assert published.status_code == 200, published.text + server.output()
        live = requests.get(f"{server.url}/feed/demo", timeout=10).text

    result = publish(migrated, sftp)
    assert result.returncode == 0, result.stdout + result.stderr

    listed = json.loads((sftp.path / "feed/index.json").read_text())
    demo = next(z for z in listed if z["slug"] == "demo")
    assert demo["feed_url"] == "https://ablage.example/feed/demo"
    # Der nicht veröffentlichte zweite Zoo fehlt.
    assert [z["slug"] for z in listed] == ["demo"]

    text = (sftp.path / "feed/demo").read_text()
    assert "127.0.0.1" not in text
    channel = ElementTree.fromstring(text.encode()).find("channel")
    item = channel.find("item")
    assert item.find("enclosure").get("url") == "https://ablage.example/db/demo"
    assert item.find(f"{NS}mediaBundle").get("url") == "https://ablage.example/media-bundle/demo"
    # Dieselben Angaben wie vom Server.
    for tag in ("slug", "displayName", "version", "mediaVersion", "id"):
        assert channel.findtext(NS + tag) == ElementTree.fromstring(live.encode()).find("channel").findtext(NS + tag)

    database = migrated.root / "copy.sqlite"
    database.write_bytes(gzip.decompress((sftp.path / "db/demo").read_bytes()))
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT name FROM zoos").fetchone() == ("Demozoo",)
    with zipfile.ZipFile(io.BytesIO((sftp.path / "media-bundle/demo").read_bytes())) as archive:
        assert archive.namelist()
    assert "DirectoryIndex index.json" in (sftp.path / "feed/.htaccess").read_text()

    # Die Liste kommt nach den Feeds, die Feeds nach den Dateien.
    order = [u for u in sftp.uploads if not u.endswith(".htaccess")]
    assert order == ["db/demo", "media-bundle/demo", "feed/demo", "feed/index.json"]
    assert not list(sftp.path.rglob("*.part"))


def test_feed_reports_the_position_of_the_zoo_not_the_map_corner(migrated, sftp):
    add_zoo(migrated)
    add_zoo(migrated, "ohne", "Ohne Position")
    migrated.query("zoo", "UPDATE zoo.zoos SET latitude = 52.1, longitude = 8.1, "
                          "top_left_latitude = 53.9, top_left_longitude = 7.9 WHERE slug = 'demo'")
    migrated.query("zoo", "UPDATE zoo.zoos SET top_left_latitude = 53.9, top_left_longitude = 7.9 "
                          "WHERE slug = 'ohne'")
    assert publish(migrated, sftp).returncode == 0

    def position(slug):
        channel = ElementTree.fromstring((sftp.path / f"feed/{slug}").read_bytes()).find("channel")
        return channel.findtext(f"{NS}latitude"), channel.findtext(f"{NS}longitude")

    assert position("demo") == ("52.1", "8.1")
    assert position("ohne") == (None, None)


def test_only_changes_are_transferred(migrated, sftp):
    add_zoo(migrated)
    assert publish(migrated, sftp).returncode == 0
    logins, sftp.uploads[:] = sftp.logins, []
    assert publish(migrated, sftp).returncode == 0
    assert (sftp.logins, sftp.uploads) == (logins, [])

    (migrated.root / "sqlite/demo.sqlite.gz").write_bytes(gzip.compress(b"neu"))
    assert publish(migrated, sftp).returncode == 0
    assert "db/demo" in sftp.uploads and "media-bundle/demo" not in sftp.uploads

    # Auf der Ablage fehlt etwas: Der volle Vergleich lädt es nach.
    (sftp.path / "media-bundle/demo").unlink()
    assert publish(migrated, sftp, "--all").returncode == 0
    assert (sftp.path / "media-bundle/demo").read_bytes() == b"zip demo"


def test_deactivated_zoo_is_removed_and_nothing_else(migrated, sftp):
    add_zoo(migrated)
    add_zoo(migrated, "zwei", "Zweiter Zoo")
    (sftp.path / "db").mkdir()
    (sftp.path / "db/fremd").write_text("nicht von hier")
    assert publish(migrated, sftp).returncode == 0

    # Aktiv, aber die lokale Datei fehlt: In der Ablage bleibt alles.
    (migrated.root / "sqlite/zwei.sqlite.gz").unlink()
    assert publish(migrated, sftp).returncode == 0
    assert (sftp.path / "db/zwei").is_file() and index(sftp) == ["demo", "zwei"]

    migrated.query("zoo", "UPDATE zoo.zoos SET is_active = FALSE WHERE slug = 'zwei'")
    assert publish(migrated, sftp).returncode == 0
    for name in ("feed/zwei", "db/zwei", "media-bundle/zwei"):
        assert not (sftp.path / name).exists(), name
    assert index(sftp) == ["demo"]
    assert (sftp.path / "db/demo").is_file() and (sftp.path / "db/fremd").is_file()


def test_failed_transfer_keeps_the_old_files_and_is_retried(migrated, sftp):
    add_zoo(migrated)
    assert publish(migrated, sftp).returncode == 0
    old = (sftp.path / "db/demo").read_bytes()

    (migrated.root / "sqlite/demo.sqlite.gz").write_bytes(gzip.compress(b"neu"))
    sftp.broken = "db/demo"
    failed = publish(migrated, sftp)
    assert failed.returncode == 1 and "Übertragung gescheitert" in failed.stdout
    assert (sftp.path / "db/demo").read_bytes() == old
    assert state(migrated)["error"]["message"].startswith("Übertragung gescheitert")

    # Nicht sofort wieder, aber nach zehn Minuten.
    sftp.broken, logins = None, sftp.logins
    assert publish(migrated, sftp).returncode == 0
    assert sftp.logins == logins
    saved = state(migrated)
    saved["error"]["time"] = time.time() - 601
    (migrated.root / "sqlite/.public-upload.json").write_text(json.dumps(saved))
    assert publish(migrated, sftp).returncode == 0
    assert (sftp.path / "db/demo").read_bytes() != old
    assert state(migrated)["error"] is None


def test_password_only_goes_to_the_known_server(migrated, sftp):
    add_zoo(migrated)
    other = SftpServer(sftp.path)
    try:
        foreign = other.env()["PUBLISH_SFTP_HOSTKEY"]
    finally:
        other.close()
    result = publish(migrated, sftp, env={"PUBLISH_SFTP_HOSTKEY": foreign})
    assert result.returncode == 1 and "anderen Schlüssel" in result.stdout
    assert sftp.logins == 0 and not list(sftp.path.iterdir())
    assert PASSWORD not in result.stdout + result.stderr + json.dumps(state(migrated))


def test_incomplete_or_missing_settings(migrated, sftp):
    add_zoo(migrated)
    result = publish(migrated, sftp, env={"PUBLIC_DELIVERY_URL": ""})
    assert result.returncode == 1 and "PUBLIC_DELIVERY_URL" in result.stdout
    assert sftp.logins == 0

    unconfigured = migrated.run("tools/publish_static.py")
    assert unconfigured.stdout == "" and sftp.logins == 0


@pytest.mark.parametrize("saved, shown", [
    (None, None),
    ({"success_at": "2026-12-30T21:05:00+01:00", "error": None}, "Zuletzt übertragen: 2026-12-30 21:05"),
    ({"error": {"message": "Anmeldung abgelehnt", "at": "2026-12-30T21:05:00+01:00"}}, "Anmeldung abgelehnt"),
])
def test_config_page_shows_the_state(migrated, sftp, saved, shown):
    env = sftp.env() if saved else {}
    if saved:
        (migrated.root / "sqlite").mkdir(exist_ok=True)
        (migrated.root / "sqlite/.public-upload.json").write_text(json.dumps(saved))
    page = migrated.root / "page.py"
    page.write_text(f"import sys; sys.path.insert(0, {str(migrated.source)!r})\n"
                    "from config_app import app\nprint(app.test_client().get('/').get_data(as_text=True))\n")
    html = migrated.run(page, env=env).stdout
    assert ("Öffentliche Ablage" in html) == bool(shown)
    if shown:
        assert shown in html
    assert PASSWORD not in html
