"""Veröffentlichte Datei (ZG-0046, ZG-0047), Editor-Felder (ZG-0044) sowie
bisher ungetestete Endpunkte für Gehege und Öffnungszeiten (ZG-0055)."""

import base64
import gzip
import sqlite3
import uuid

import pytest
import requests


@pytest.fixture
def api(base_url, jwt_headers, test_zoo):
    def call(method, path, status=None, **kwargs):
        url = f"{base_url}/api/v1/zoos/{test_zoo}{path}"
        response = requests.request(method, url, headers=jwt_headers, **kwargs)
        if status:
            assert response.status_code == status, f"{method} {path}: {response.text}"
        return response
    return call


@pytest.fixture
def entry(api):
    return next(row for row in api("GET", "/enclosure_species", 200).json() if row["enclosure_id"])


def published(base_url, jwt_headers, zoo, tmp_path):
    requests.post(f"{base_url}/api/v1/zoos/{zoo}/publish", headers=jwt_headers).raise_for_status()
    token = requests.post(f"{base_url}/api/v1/auth/app_register",
                          json={"device_id": str(uuid.uuid4())}).json()["app_token"]
    response = requests.get(f"{base_url}/db/{zoo}", headers={"Authorization": f"Bearer {token}"})
    response.raise_for_status()
    data = response.content
    path = tmp_path / "zoo.sqlite"
    path.write_bytes(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)
    return sqlite3.connect(path)


def test_published_file_contains_only_public_data(api, entry, base_url, jwt_headers, test_zoo, tmp_path):
    base = f"/enclosure_species/{entry['id']}"
    created = []
    for public, time in ((True, "05:05"), (False, "05:10")):
        response = api("POST", f"{base}/feeding_times", 201,
                       json={"feeding_time": time, "is_public": public, "note": f"f-{public}"})
        created.append(f"{base}/feeding_times/{response.json()['id']}")
        response = api("POST", f"{base}/births", 201,
                       json={"birth_date": "2026-01-02", "is_public": public, "note": f"b-{public}"})
        created.append(f"{base}/births/{response.json()['id']}")
    try:
        db = published(base_url, jwt_headers, test_zoo, tmp_path)
        for table, prefix in (("feeding_times", "f"), ("births", "b")):
            notes = {row[0] for row in db.execute(f"SELECT note FROM {table}")}
            assert f"{prefix}-True" in notes and f"{prefix}-False" not in notes
            assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE is_public = 0").fetchone() == (0,)
        for table in ("houses", "enclosures"):
            assert db.execute(f"SELECT COUNT(*) FROM {table} WHERE notes IS NOT NULL").fetchone() == (0,)
    finally:
        for path in created:
            api("DELETE", path)


def test_published_file_carries_the_announced_version(base_url, jwt_headers, test_zoo, tmp_path):
    def announced():
        zoo = requests.get(f"{base_url}/feed").json()
        return next(z["version"] for z in zoo if z["slug"] == test_zoo)

    for _ in range(2):
        db = published(base_url, jwt_headers, test_zoo, tmp_path)
        stored = db.execute("SELECT data_version FROM zoos").fetchone()[0]
        db.close()
        assert stored == announced()


def test_published_file_has_qr_flag_and_house_domain(api, base_url, jwt_headers, test_zoo, tmp_path):
    admin = f"{base_url}/api/v1/admin/zoos/{test_zoo}"
    domain = api("GET", "/domains", 200).json()[0]["id"]
    house = api("POST", "/houses", 201, json={"name": "Exporthaus", "domain_id": domain}).json()["id"]
    try:
        assert requests.put(admin, headers=jwt_headers, json={"qr_code_enable": "ja"}).status_code == 400
        assert requests.put(admin, headers=jwt_headers, json={"qr_code_enable": True}).status_code == 200
        assert requests.get(admin, headers=jwt_headers).json()["qr_code_enable"] is True
        db = published(base_url, jwt_headers, test_zoo, tmp_path)
        assert db.execute("SELECT qr_code_enable FROM zoos").fetchone() == (1,)
        assert db.execute("SELECT domain_id FROM houses WHERE id = ?", (house,)).fetchone() == (domain,)
    finally:
        requests.put(admin, headers=jwt_headers, json={"qr_code_enable": False})
        api("DELETE", f"/houses/{house}")


def test_editor_gets_domain_names(api, entry):
    domain = api("GET", "/domains", 200).json()[0]
    api("PUT", f"/enclosure_species/{entry['id']}", 200, json={"domain_id": domain["id"]})
    try:
        for path in ("/enclosure_species", "/enclosures"):
            row = next(r for r in api("GET", path, 200).json() if r["id"] == entry["id"])
            assert row["domain_name"] == domain["name"], path
        single = api("GET", f"/enclosure_species/{entry['id']}", 200).json()
        assert single["domain_name"] == domain["name"]
    finally:
        api("PUT", f"/enclosure_species/{entry['id']}", 200, json={"domain_id": entry["domain_id"]})


@pytest.mark.parametrize("kind", ["enclosure", "houses"])
def test_create_change_clear_position_delete(api, kind):
    item = api("POST", f"/{kind}", 201,
               json={"name": f"Neu {kind}", "latitude": 52.0, "longitude": 8.0}).json()["id"]
    try:
        def stored():
            return next(r for r in api("GET", f"/{kind}", 200).json() if r["id"] == item)
        assert stored()["latitude"] == 52.0
        api("PUT", f"/{kind}/{item}", 200, json={"name": "Umbenannt"})
        assert (stored()["name"], stored()["latitude"]) == ("Umbenannt", 52.0)
        api("PUT", f"/{kind}/{item}", 200, json={"latitude": None, "longitude": None})
        assert stored()["latitude"] is None
        if kind == "houses":
            assert api("GET", f"/houses/{item}", 200).json()["enclosure_count"] == 0
    finally:
        api("DELETE", f"/{kind}/{item}", 200)
    assert api("GET", f"/{kind}/{item}").status_code == 404


@pytest.mark.parametrize("target", ["zoo", "houses", "locations"])
def test_opening_hours_lifecycle(api, target):
    if target == "zoo":
        path = "/opening_hours"
    else:
        items = api("GET", f"/{target}", 200).json()
        if not items:
            pytest.fail(f"Testzoo ohne Einträge: {target}")
        path = f"/{target}/{items[0]['id']}/opening_hours"
    # Eigener Zeitraum: Der Testzoo hat schon Zeiten, derselbe Zeitraum doppelt ergibt 409.
    body = {"day_of_week": "monday", "open_time": "09:00", "close_time": "17:00", "label": "Probe",
            "valid_from": "2030-01-01"}
    created = api("POST", path, 201, json=body).json()["id"]
    try:
        row = next(r for r in api("GET", path, 200).json() if r["id"] == created)
        assert (row["day_of_week_id"], row["open_time"][:5]) == (0, "09:00")
        api("PUT", f"{path}/{created}", 200, json={"close_time": "18:30"})
        assert api("GET", f"{path}/{created}", 200).json()["close_time"][:5] == "18:30"
    finally:
        api("DELETE", f"{path}/{created}", 200)
    assert api("GET", f"{path}/{created}").status_code == 404


def test_zoo_map_overlay_upload_replace_delete(base_url, jwt_headers, test_zoo):
    auth = {"Authorization": jwt_headers["Authorization"]}
    detail = f"{base_url}/api/v1/admin/zoos/{test_zoo}"

    def stored():
        return requests.get(detail, headers=jwt_headers).json()

    def upload(entity_id):
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
        return requests.post(f"{base_url}/api/v1/media/zoo/{entity_id}", headers=auth,
                             data={"zoo": test_zoo, "label": "map_overlay"},
                             files={"file": ("plan.png", png, "image/png")})

    zoo_id = stored()["id"]
    assert upload(zoo_id + 999999).status_code == 404
    first = upload(zoo_id)
    assert first.status_code == 201, first.text
    first_path = stored()["map_overlay_1_path"]
    assert requests.get(f"{base_url}/api/v1/files/{first_path}", headers=auth).status_code == 200

    second = upload(zoo_id)
    assert second.status_code == 201, second.text
    assert stored()["map_overlay_1_id"] == second.json()["id"]
    assert requests.get(f"{base_url}/api/v1/files/{first_path}", headers=auth).status_code == 404

    response = requests.delete(f"{base_url}/api/v1/media/{second.json()['id']}",
                               headers=auth, params={"zoo": test_zoo})
    assert response.status_code == 200, response.text
    assert stored()["map_overlay_1_path"] is None


def test_published_file_names_the_domain_image(api, base_url, jwt_headers, test_zoo, tmp_path):
    auth = {"Authorization": jwt_headers["Authorization"]}
    domain = api("GET", "/domains", 200).json()[0]
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
    upload = requests.post(f"{base_url}/api/v1/media/domain/{domain['id']}", headers=auth,
                           data={"zoo": test_zoo}, files={"file": ("bereich.png", png, "image/png")})
    assert upload.status_code == 201, upload.text
    try:
        db = published(base_url, jwt_headers, test_zoo, tmp_path)
        rows = db.execute("SELECT entity_id FROM media WHERE entity_type = 'domain'").fetchall()
        db.close()
        assert (domain["id"],) in rows
    finally:
        requests.delete(f"{base_url}/api/v1/media/{upload.json()['id']}", headers=auth, params={"zoo": test_zoo})
