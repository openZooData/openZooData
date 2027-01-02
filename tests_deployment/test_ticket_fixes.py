"""Je ein Test für ZG-0048 und ZG-0077 bis ZG-0085."""

import hashlib
import shutil
import uuid
from urllib.parse import urlsplit

import pytest
import requests

from server import ADMIN_EMAIL, create_admin, running
from test_static_publishing import add_zoo

PASSWORD = "Neues-Passwort-123"


@pytest.fixture
def site(migrated):
    create_admin(migrated)
    add_zoo(migrated)
    with running(migrated) as server:
        yield migrated, server, server.admin_headers()


def login(server, email, password):
    return requests.post(f"{server.url}/api/v1/auth/login",
                         json={"email": email, "password": password}, timeout=10).status_code


def invite(server, admin, email="neu@example.test"):
    response = requests.post(f"{server.url}/api/v1/auth/register", headers=admin,
                             json={"email": email}, timeout=10)
    assert response.status_code == 201, response.text
    return urlsplit(response.json()["invite_url"]).path


def test_zg0048_deactivated_zoo_is_not_delivered(site):
    installation, server, _ = site
    token = {"Authorization": f"Bearer {server.app_token().json()['app_token']}"}
    assert requests.get(f"{server.url}/db/demo", headers=token, timeout=10).status_code == 200
    installation.query("zoo", "UPDATE zoo.zoos SET is_active = FALSE")
    assert requests.get(f"{server.url}/db/demo", headers=token, timeout=10).status_code == 404


def test_zg0077_invite_link_sets_the_password(site):
    _, server, admin = site
    url = server.url + invite(server, admin)
    page = requests.get(url, timeout=10)
    assert page.status_code == 200 and "Zugang einrichten" in page.text
    assert page.headers["Cache-Control"] == "no-store"
    differing = requests.post(url, data={"new": PASSWORD, "repeat": PASSWORD + "x"}, timeout=10)
    assert differing.status_code == 400 and "nicht überein" in differing.text
    done = requests.post(url, data={"new": PASSWORD, "repeat": PASSWORD}, timeout=10)
    assert done.status_code == 200 and "ist gesetzt" in done.text
    assert login(server, "neu@example.test", PASSWORD) == 200
    again = requests.post(url, data={"new": PASSWORD, "repeat": PASSWORD}, timeout=10)
    assert again.status_code == 400 and "schon benutzt" in again.text


def test_zg0078_reset_link_sets_the_password(site):
    installation, server, _ = site
    token = uuid.uuid4().hex
    installation.query("auth", "INSERT INTO auth.password_resets (user_id, reset_token_hash, reset_expires) "
                               "SELECT id, %s, NOW() + INTERVAL '1 hour' FROM auth.users WHERE email = %s",
                       (hashlib.sha256(token.encode()).hexdigest(), ADMIN_EMAIL))
    url = f"{server.url}/admin/reset/{token}"
    assert "Passwort zurücksetzen" in requests.get(url, timeout=10).text
    done = requests.post(url, data={"new": PASSWORD, "repeat": PASSWORD}, timeout=10)
    assert done.status_code == 200, done.text
    assert login(server, ADMIN_EMAIL, PASSWORD) == 200


def test_zg0079_proposals_can_be_decided(site):
    installation, server, admin = site
    for verb, status in (("approve", "approved"), ("reject", "rejected")):
        [(proposal,)] = installation.query(
            "auth", "INSERT INTO auth.species_proposals (german_name) VALUES ('Okapi') RETURNING id")
        response = requests.put(f"{server.url}/api/v1/admin/proposals/{proposal}/{verb}",
                                headers=admin, json={}, timeout=10)
        assert response.status_code == 200, response.text
        assert installation.query("auth", "SELECT status FROM auth.species_proposals WHERE id = %s",
                                  (proposal,)) == [(status,)]


def tenant(server, admin, name):
    response = requests.post(f"{server.url}/api/v1/admin/tenants", headers=admin,
                             json={"name": name, "plan": "free"}, timeout=10)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_zg0080_and_zg0085_zoo_is_moved_and_removed(site):
    installation, server, admin = site
    first, second = tenant(server, admin, "Eins"), tenant(server, admin, "Zwei")
    api = f"{server.url}/api/v1/admin"
    assigned = lambda: installation.query("auth", "SELECT tenant_id FROM auth.tenant_zoos")
    assert requests.post(f"{api}/tenants/{first}/zoos", headers=admin,
                         json={"zoo_slug": "demo"}, timeout=10).status_code == 201
    move = lambda target: requests.put(f"{api}/zoos/demo/tenant", headers=admin,
                                       json={"tenant_id": target}, timeout=10).status_code
    assert move(999999) == 404 and assigned() == [(first,)]
    assert move(second) == 200 and assigned() == [(second,)]
    remove = lambda: requests.delete(f"{api}/tenants/{second}/zoos/demo", headers=admin, timeout=10).status_code
    assert remove() == 200 and assigned() == []
    assert remove() == 404


def test_zg0081_settings_are_checked(site):
    installation, server, admin = site
    put = lambda key, value: requests.put(f"{server.url}/api/v1/admin/settings/{key}", headers=admin,
                                          json={"value": value}, timeout=10).status_code
    stored = lambda key: installation.query("auth", "SELECT value FROM auth.system_settings WHERE key = %s", (key,))
    for value in ("abc", -5, 0, True, "1.5"):
        assert put("admin_invite_token_minutes", value) == 400, value
    assert put("admin_invite_token_minutes", 30) == 200 and stored("admin_invite_token_minutes") == [("30",)]
    assert put("publish_notification_enabled", "vielleicht") == 400
    assert put("publish_notification_enabled", False) == 200
    assert stored("publish_notification_enabled") == [("false",)]
    assert put("gibt_es_nicht", "1") == 404


def test_zg0082_test_cleanup_endpoint_is_gone(site):
    _, server, admin = site
    response = requests.delete(f"{server.url}/api/v1/admin/test-fixtures/rbac", headers=admin, timeout=10)
    assert response.status_code == 404


@pytest.mark.parametrize("kind", ["locations", "houses"])
def test_zg0083_several_periods_per_weekday(site, kind):
    installation, server, admin = site
    [(entity,)] = installation.query(
        "zoo", f"INSERT INTO zoo.{kind} (zoo_id, name) SELECT id, 'Ort' FROM zoo.zoos RETURNING id")
    url = f"{server.url}/api/v1/zoos/demo/{kind}/{entity}/opening_hours"
    summer = {"day_of_week": 0, "open_time": "09:00", "close_time": "18:00", "valid_from": "2027-04-01"}
    winter = {**summer, "close_time": "16:00", "valid_from": "2027-11-01"}
    post = lambda body: requests.post(url, headers=admin, json=body, timeout=10)
    assert post(summer).status_code == 201
    second = post(winter)
    assert second.status_code == 201, second.text
    assert post(summer).status_code == 409
    changed = requests.put(f"{url}/{second.json()['id']}", headers=admin, json=summer, timeout=10)
    assert changed.status_code == 409, changed.text


def test_zg0084_long_passwords_are_refused_without_server_error(site):
    _, server, admin = site
    path = invite(server, admin)
    token = path.rsplit("/", 1)[1]
    long = "x" * 73
    accepted = requests.post(f"{server.url}/api/v1/auth/invite/{token}", json={"password": long}, timeout=10)
    assert accepted.status_code == 400, accepted.text
    page = requests.post(server.url + path, data={"new": long, "repeat": long}, timeout=10)
    assert page.status_code == 400 and "72 Byte" in page.text
    reset = requests.post(f"{server.url}/api/v1/auth/password-reset/confirm",
                          json={"token": "egal", "new_password": long}, timeout=10)
    assert reset.status_code == 400, reset.text
    assert login(server, ADMIN_EMAIL, long) == 403


@pytest.mark.parametrize("kind", ["locations", "houses", "zoo"])
@pytest.mark.parametrize("day", [None, 0])
def test_zg0087_and_zg0088_same_opening_hours_only_once(site, kind, day):
    installation, server, admin = site
    path = ""
    if kind != "zoo":
        [(entity,)] = installation.query(
            "zoo", f"INSERT INTO zoo.{kind} (zoo_id, name) SELECT id, 'Ort' FROM zoo.zoos RETURNING id")
        path = f"/{kind}/{entity}"
    url = f"{server.url}/api/v1/zoos/demo{path}/opening_hours"
    body = {"day_of_week": day, "open_time": "09:00", "close_time": "18:00"}
    post = lambda body: requests.post(url, headers=admin, json=body, timeout=10)
    assert post(body).status_code == 201
    assert post(body).status_code == 409
    later = post({**body, "valid_from": "2027-11-01"})
    assert later.status_code == 201, later.text
    changed = requests.put(f"{url}/{later.json()['id']}", headers=admin, json={**body, "valid_from": None}, timeout=10)
    assert changed.status_code == 409, changed.text


def test_zg0087_migration_names_duplicates_and_deletes_nothing(installation, tmp_path):
    older = tmp_path / "migrations"
    shutil.copytree(installation.source / "migrations", older)
    (older / "zoo" / "0008_no_duplicate_opening_hours.sql").unlink()
    installation.run("tools/migrate.py", env={"MIGRATIONS_DIR": str(older)})
    add_zoo(installation)
    for _ in range(2):
        installation.query("zoo", "INSERT INTO zoo.zoo_opening_hours (zoo_id, open_time, close_time) "
                                  "SELECT id, '09:00', '18:00' FROM zoo.zoos")

    result = installation.run("tools/migrate.py", check=False)
    assert result.returncode == 1
    assert "Zoo demo (Täglich)" in result.stdout + result.stderr
    assert installation.query("zoo", "SELECT count(*) FROM zoo.zoo_opening_hours") == [(2,)]

    installation.query("zoo", "DELETE FROM zoo.zoo_opening_hours "
                              "WHERE id = (SELECT max(id) FROM zoo.zoo_opening_hours)")
    installation.run("tools/migrate.py")
