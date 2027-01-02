"""Specs: openzoodata/zoo-settings, openzoodata/static-delivery (Ziel je Zoo)."""

import gzip
import json
import sqlite3

import pytest
import requests

from server import create_admin, running
from sftp_server import PASSWORD, USER, SftpServer
from test_demo import fill
from test_static_publishing import add_zoo, publish, sftp  # noqa: F401  (sftp ist eine Fixture)


@pytest.fixture
def other(tmp_path):
    root = tmp_path / "eigene"
    root.mkdir()
    server = SftpServer(root)
    server.path = root
    yield server
    server.close()


@pytest.fixture
def server(migrated):
    add_zoo(migrated)
    add_zoo(migrated, "zwei", "Zweiter Zoo")
    create_admin(migrated)
    with running(migrated) as running_server:
        running_server.headers = running_server.admin_headers()
        yield running_server


def url(server, zoo="demo"):
    return f"{server.url}/api/v1/admin/zoos/{zoo}/settings"


def target(server_sftp, name="eigene", **changes):
    env = server_sftp.env()
    return {"public_url": f"https://{name}.example", "host": "127.0.0.1", "port": server_sftp.port,
            "username": USER, "password": PASSWORD, "hostkey": env["PUBLISH_SFTP_HOSTKEY"], **changes}


def save(server, body, zoo="demo", expected=200):
    response = requests.put(url(server, zoo), json=body, headers=server.headers, timeout=10)
    assert response.status_code == expected, response.text
    return response


def read(server, zoo="demo"):
    return requests.get(url(server, zoo), headers=server.headers, timeout=10).json()


def listed(server_sftp):
    return [z["slug"] for z in json.loads((server_sftp.path / "feed/index.json").read_text())]


def test_only_managers_may_see_or_change(server):
    for method, suffix in (("get", ""), ("put", ""), ("post", "/hostkey")):
        response = requests.request(method, url(server) + suffix, json={"analytics_url": None}, timeout=10)
        assert response.status_code in (401, 403), (method, suffix)


def test_password_is_stored_encrypted_and_never_returned(migrated, server, other):
    save(server, {"publish": target(other)})
    response = requests.get(url(server), headers=server.headers, timeout=10)
    body = response.json()
    assert body["publish"]["has_password"] is True
    assert body["publish"]["fingerprint"].startswith("SHA256:")
    assert PASSWORD not in response.text
    stored = migrated.query("zoo", "SELECT sftp_password FROM zoo.zoo_settings")[0][0]
    assert stored and PASSWORD not in stored
    assert PASSWORD not in server.output()


def test_password_is_kept_only_for_the_same_server_and_user(server, other, sftp):
    save(server, {"publish": target(other)})
    save(server, {"publish": target(other, password="", public_url="https://neu.example")})
    assert read(server)["publish"]["public_url"] == "https://neu.example"
    # Anderer Port oder Benutzer: Das gespeicherte Passwort darf nicht mitwandern.
    save(server, {"publish": target(sftp, password="")}, expected=400)
    save(server, {"publish": target(other, password="", username="jemand")}, expected=400)


@pytest.mark.parametrize("changes", [
    {"hostkey": ""}, {"hostkey": "ssh-ed25519 kaputt"}, {"public_url": "http://offen.example"},
    {"host": "a b"}, {"port": 0}, {"username": ""}, {"password": ""},
])
def test_invalid_input_changes_nothing(server, other, changes):
    save(server, {"publish": target(other, **changes)}, expected=400)
    assert read(server)["publish"] is None


def test_hostkey_is_read_without_signing_in(server, other):
    response = requests.post(url(server) + "/hostkey", headers=server.headers, timeout=20,
                             json={"host": "127.0.0.1", "port": other.port})
    assert response.status_code == 200, response.text
    assert response.json()["hostkey"] == other.env()["PUBLISH_SFTP_HOSTKEY"]
    assert other.logins == 0
    assert read(server)["publish"] is None


def test_each_target_gets_its_own_zoos(migrated, server, sftp, other):
    save(server, {"publish": target(other)})
    result = publish(migrated, sftp)
    assert result.returncode == 0, result.stdout + result.stderr
    assert listed(other) == ["demo"] and listed(sftp) == ["zwei"]
    assert "https://eigene.example/db/demo" in (other.path / "feed/demo").read_text()
    assert "eigene.example" in (other.path / "feed/index.json").read_text()
    assert not (sftp.path / "db/demo").exists() and not (other.path / "db/zwei").exists()
    status = read(server)["status"]
    assert status["published"] is True and status["error"] is None
    # Nichts geändert: keine neue Anmeldung.
    logins = (sftp.logins, other.logins)
    assert publish(migrated, sftp).returncode == 0
    assert (sftp.logins, other.logins) == logins


def test_own_target_works_without_env(migrated, server, other):
    save(server, {"publish": target(other)})
    result = migrated.run("tools/publish_static.py", check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert listed(other) == ["demo"]


def test_new_target_cleans_up_the_old_one(migrated, server, sftp, other, tmp_path):
    save(server, {"publish": target(other)})
    assert publish(migrated, sftp).returncode == 0
    third = tmp_path / "dritte"
    third.mkdir()
    next_server = SftpServer(third)
    try:
        save(server, {"publish": target(next_server, "dritte")})
        assert publish(migrated, sftp).returncode == 0
        assert (third / "db/demo").is_file()
        assert not (other.path / "db/demo").exists() and not (other.path / "feed/demo").exists()
        assert json.loads((other.path / "feed/index.json").read_text()) == []
        assert migrated.query("zoo", "SELECT count(*) FROM zoo.publish_retired")[0][0] == 0

        # Zurück auf die Ablage aus der .env.
        save(server, {"publish": None})
        assert publish(migrated, sftp).returncode == 0
        assert (sftp.path / "db/demo").is_file() and not (third / "db/demo").exists()
        assert listed(sftp) == ["demo", "zwei"]
        assert migrated.query("zoo", "SELECT count(*) FROM zoo.publish_retired")[0][0] == 0
    finally:
        next_server.close()


def test_unreachable_target_does_not_stop_the_others(migrated, server, sftp, other):
    save(server, {"publish": target(other, password="falsch")})
    result = publish(migrated, sftp)
    assert result.returncode == 1 and "Anmeldung abgelehnt" in result.stdout
    assert listed(sftp) == ["zwei"]
    assert read(server)["status"]["error"] == "Anmeldung abgelehnt"

    page = migrated.root / "page.py"
    page.write_text(f"import sys; sys.path.insert(0, {str(migrated.source)!r})\n"
                    "from config_app import app\nprint(app.test_client().get('/').get_data(as_text=True))\n")
    html = migrated.run(page, env=sftp.env()).stdout
    assert "demo: Anmeldung abgelehnt" in html and "falsch" not in html and "127.0.0.1:" + str(other.port) not in html


@pytest.mark.parametrize("address", [None, "https://zaehlen.example"])
def test_export_contains_the_analytics_server(migrated, address):
    fill(migrated)
    with running(migrated) as server:
        server.headers = server.admin_headers()
        if address:
            save(server, {"analytics_url": address + "/"})
        response = requests.post(f"{server.url}/api/v1/zoos/demo/publish", headers=server.headers, timeout=60)
        assert response.status_code == 200, response.text + server.output()
    database = migrated.root / "copy.sqlite"
    database.write_bytes(gzip.decompress((migrated.root / "sqlite/demo.sqlite.gz").read_bytes()))
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT analytics_url FROM zoos").fetchone() == (address,)


def test_tenant_admin_of_the_zoo_may_but_zoo_admin_may_not(migrated, server):
    user = migrated.query("auth", "SELECT id FROM auth.users")[0][0]
    zoo = migrated.query("zoo", "SELECT id FROM zoo.zoos WHERE slug = 'demo'")[0][0]
    migrated.query("auth", "DELETE FROM auth.user_global_roles")
    migrated.query("auth", "INSERT INTO auth.user_zoo_roles (user_id, zoo_id, role) VALUES (%s, %s, 'zoo_admin')",
                   (user, zoo))
    save(server, {"analytics_url": "https://zaehlen.example"}, expected=403)

    migrated.query("auth", "INSERT INTO auth.tenants (id, name) VALUES (90, 'Mandant')")
    migrated.query("auth", "INSERT INTO auth.tenant_zoos (tenant_id, zoo_id) VALUES (90, %s)", (zoo,))
    migrated.query("auth", "UPDATE auth.users SET tenant_id = 90")
    migrated.query("auth", "INSERT INTO auth.user_tenant_roles (user_id, tenant_id, role) "
                           "VALUES (%s, 90, 'tenant_admin')", (user,))
    save(server, {"analytics_url": "https://zaehlen.example"})
    save(server, {"analytics_url": None}, zoo="zwei", expected=403)
