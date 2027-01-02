"""Anmeldung, Rechte und Audit (ZG-0041, ZG-0043, ZG-0050, ZG-0051)."""

import bcrypt
import pytest
import requests

from server import create_admin, running

PASSWORD = "ein-langes-Passwort"


@pytest.fixture
def world(migrated):
    """Zwei Tenants, ein Zoo je Tenant, ein Super-Admin."""
    create_admin(migrated)
    migrated.query("zoo", "INSERT INTO zoo.zoos (id, slug, name, is_active) "
                          "VALUES (1, 'eins', 'Eins', TRUE), (2, 'zwei', 'Zwei', TRUE)")
    migrated.query("auth", "INSERT INTO auth.tenants (id, name) VALUES (1, 'A'), (2, 'B')")
    migrated.query("auth", "INSERT INTO auth.tenant_zoos (tenant_id, zoo_id) VALUES (1, 1), (2, 2)")
    with running(migrated) as server:
        yield migrated, server


def add_user(installation, email, tenant=1, tenant_admin=False, zoo_roles=()):
    hashed = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(4)).decode()
    [(user_id,)] = installation.query(
        "auth", "INSERT INTO auth.users (email, password_hash, tenant_id, must_change_password) "
                "VALUES (%s, %s, %s, FALSE) RETURNING id", (email, hashed, tenant))
    if tenant_admin:
        installation.query("auth", "INSERT INTO auth.user_tenant_roles (user_id, tenant_id, role) "
                                   "VALUES (%s, %s, 'tenant_admin')", (user_id, tenant))
    for role in zoo_roles:
        installation.query("auth", "INSERT INTO auth.user_zoo_roles (user_id, zoo_id, role) "
                                   "VALUES (%s, 1, %s)", (user_id, role))
    return user_id


def login(server, email):
    response = requests.post(f"{server.url}/api/v1/auth/login",
                             json={"email": email, "password": PASSWORD}, timeout=10)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def status(server, method, path, headers=None, **kwargs):
    return requests.request(method, server.url + path, headers=headers, timeout=10, **kwargs).status_code


@pytest.mark.parametrize("path", ["/api/v1/zoos/eins/domains", "/api/v1/admin/tenants/1",
                                  "/api/v1/files/species/x.png", "/api/v1/media/species/1"])
def test_missing_or_broken_login_is_401(world, path):
    _, server = world
    assert status(server, "GET", path) == 401
    assert status(server, "GET", path, {"Authorization": "Bearer abgelaufen"}) == 401


def test_missing_right_stays_403(world):
    installation, server = world
    add_user(installation, "leser@example.test", zoo_roles=["viewer"])
    headers = login(server, "leser@example.test")
    assert status(server, "POST", "/api/v1/zoos/eins/domains", headers, json={"name": "x"}) == 403


@pytest.mark.parametrize("statement", [
    "UPDATE auth.users SET is_active = FALSE WHERE email = 'weg@example.test'",
    "UPDATE auth.tenants SET is_active = FALSE WHERE id = 1",
])
def test_deactivation_ends_access_immediately(world, statement):
    installation, server = world
    add_user(installation, "weg@example.test", tenant_admin=True)
    headers = login(server, "weg@example.test")
    assert status(server, "GET", "/api/v1/zoos/eins/domains", headers) == 200
    installation.query("auth", statement)
    for path in ("/api/v1/zoos/eins/domains", "/api/v1/admin/tenants/1", "/api/v1/media/species/1"):
        assert status(server, "GET", path, headers) == 401, path


def test_several_zoo_roles_add_up(world):
    installation, server = world
    add_user(installation, "beide@example.test", zoo_roles=["viewer", "editor"])
    headers = login(server, "beide@example.test")
    assert status(server, "POST", "/api/v1/zoos/eins/domains", headers, json={"name": "x"}) == 201


def test_tenant_role_only_in_own_tenant(world):
    installation, server = world
    user_id = add_user(installation, "a@example.test")
    admin = server.admin_headers()
    path = f"/api/v1/admin/users/{user_id}/roles/tenant"
    assert status(server, "POST", path, admin, json={"tenant_id": 2, "role": "tenant_admin"}) == 400
    assert status(server, "POST", path, admin, json={"tenant_id": 1, "role": "tenant_admin"}) == 201
    # Ein früher falsch vergebener Eintrag wirkt nicht.
    installation.query("auth", "INSERT INTO auth.user_tenant_roles (user_id, tenant_id, role) "
                               "VALUES (%s, 2, 'tenant_admin')", (user_id,))
    headers = login(server, "a@example.test")
    assert status(server, "GET", "/api/v1/admin/tenants/2", headers) == 403
    assert status(server, "PUT", "/api/v1/admin/zoos/zwei", headers, json={"name": "x"}) == 403


def test_tenant_admin_saves_zoo_with_unchanged_state(world):
    installation, server = world
    add_user(installation, "a@example.test", tenant_admin=True)
    headers = login(server, "a@example.test")
    path = "/api/v1/admin/zoos/eins"
    assert status(server, "PUT", path, headers, json={"name": "Neu", "is_active": True}) == 200
    assert status(server, "PUT", path, headers, json={"name": "Aus", "is_active": False}) == 403
    assert installation.query("zoo", "SELECT name, is_active FROM zoo.zoos WHERE id = 1") == [("Neu", True)]


def test_audit_survives_long_request_id_and_domain_upload(world):
    installation, server = world
    requests.post(f"{server.url}/api/v1/auth/login", headers={"X-Request-ID": "x" * 500},
                  json={"email": "niemand@example.test", "password": "falsch"}, timeout=10)
    assert installation.query("auth", "SELECT length(request_id) FROM auth.audit_log "
                                      "WHERE action = 'login_failed'") == [(64,)]
    installation.query("auth", "INSERT INTO auth.audit_log (action, target_type) VALUES ('t', 'domain')")


def test_old_ip_addresses_are_shortened(migrated):
    for ip, age in (("203.0.113.77", 40), ("2001:db8:1:2::9", 40), ("fe80::1", 40),
                    ("kaputt", 40), ("198.51.100.5", 1)):
        migrated.query("auth", "INSERT INTO auth.audit_log (action, actor_ip, created_at) "
                               "VALUES ('t', %s, now() - make_interval(days => %s))", (ip, age))
    migrated.run("tools/audit_anonymize_ips.py")
    assert "0 IP-Adressen" in migrated.run("tools/audit_anonymize_ips.py").stdout
    assert [row[0] for row in migrated.query("auth", "SELECT actor_ip FROM auth.audit_log ORDER BY id")] == [
        "203.0.113.0", "2001:db8:1::", "fe80::", None, "198.51.100.5"]


def test_zg0076_required_password_change(world):
    installation, server = world
    add_user(installation, "neu@example.test")
    installation.query("auth", "UPDATE auth.users SET must_change_password = TRUE WHERE email = 'neu@example.test'")

    def sign_in(password):
        return requests.post(f"{server.url}/api/v1/auth/login",
                             json={"email": "neu@example.test", "password": password}, timeout=10)

    def change(current, new):
        return requests.post(f"{server.url}/api/v1/auth/password/change", timeout=10,
                             json={"email": "Neu@example.test ", "password": current, "new_password": new})

    before = sign_in(PASSWORD).json()
    assert before["must_change_password"] is True
    assert change("falsches-Passwort", "ein-ganz-neues-Passwort").status_code == 403
    assert change(PASSWORD, "zu-kurz").status_code == 400
    assert change(PASSWORD, PASSWORD).status_code == 400
    assert change(PASSWORD, "ein-ganz-neues-Passwort").status_code == 200
    assert sign_in(PASSWORD).status_code == 403
    assert sign_in("ein-ganz-neues-Passwort").json()["must_change_password"] is False
    # Die Sitzung von vorher ist beendet.
    assert requests.post(f"{server.url}/api/v1/auth/refresh",
                         json={"refresh_token": before["refresh_token"]}, timeout=10).status_code in (401, 403)
