"""
Trennung zwischen Zoos: Änderungen über die Adresse eines Zoos dürfen nur
dessen eigene Datensätze treffen und nur auf eigene Bereiche, Häuser und
Gehege verweisen (ZG-0035, ZG-0036, ZG-0037).

Braucht TEST_FOREIGN_ZOO, einen zweiten Zoo mit mindestens einem Gehege und
einem Haus. scripts/test.sh legt ihn an.
"""

import os

import pytest
import requests

# Pfad in der API
KINDS = ["enclosure", "houses"]
POSITION = {"latitude": 10.005, "longitude": 10.005}


@pytest.fixture(scope="module")
def foreign_zoo():
    slug = os.getenv("TEST_FOREIGN_ZOO")
    if not slug:
        pytest.skip("TEST_FOREIGN_ZOO nicht gesetzt")
    return slug


def listing(base_url, headers, zoo, kind):
    response = requests.get(f"{base_url}/api/v1/zoos/{zoo}/{kind}", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data, f"{zoo} braucht mindestens einen Eintrag unter {kind}"
    return data


def put(base_url, headers, zoo, kind, item_id, body):
    return requests.put(f"{base_url}/api/v1/zoos/{zoo}/{kind}/{item_id}", headers=headers, json=body)


@pytest.mark.parametrize("kind", KINDS)
def test_position_of_foreign_zoo_is_protected(base_url, jwt_headers, test_zoo, foreign_zoo, kind):
    before = listing(base_url, jwt_headers, foreign_zoo, kind)
    response = put(base_url, jwt_headers, test_zoo, kind, before[0]["id"], POSITION)
    assert response.status_code == 404, response.text
    assert listing(base_url, jwt_headers, foreign_zoo, kind) == before


@pytest.mark.parametrize("kind", KINDS)
def test_position_of_unknown_id(base_url, jwt_headers, test_zoo, foreign_zoo, kind):
    response = put(base_url, jwt_headers, test_zoo, kind, 999999, POSITION)
    assert response.status_code == 404, response.text


@pytest.mark.parametrize("kind", KINDS)
def test_own_position_alone_can_be_changed(base_url, jwt_headers, test_zoo, foreign_zoo, kind):
    item = listing(base_url, jwt_headers, test_zoo, kind)[0]
    response = put(base_url, jwt_headers, test_zoo, kind, item["id"], POSITION)
    assert response.status_code == 200, response.text
    stored = next(i for i in listing(base_url, jwt_headers, test_zoo, kind) if i["id"] == item["id"])
    assert float(stored["latitude"]) == POSITION["latitude"]
    assert float(stored["longitude"]) == POSITION["longitude"]


@pytest.mark.parametrize("kind", KINDS)
def test_invalid_coordinates(base_url, jwt_headers, test_zoo, foreign_zoo, kind):
    item = listing(base_url, jwt_headers, test_zoo, kind)[0]
    response = put(base_url, jwt_headers, test_zoo, kind, item["id"], {"latitude": 200, "longitude": 10})
    assert response.status_code == 400, response.text


# ---------------------------------------------------------------------------
# Löschen fremder Tiereinträge
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["enclosures", "enclosure_species"])
def test_delete_of_foreign_entry(base_url, jwt_headers, test_zoo, foreign_zoo, kind):
    before = listing(base_url, jwt_headers, foreign_zoo, "enclosure_species")
    response = requests.delete(f"{base_url}/api/v1/zoos/{test_zoo}/{kind}/{before[0]['id']}",
                               headers=jwt_headers)
    assert response.status_code == 404, response.text
    assert listing(base_url, jwt_headers, foreign_zoo, "enclosure_species") == before


# ---------------------------------------------------------------------------
# Verweise auf fremde Bereiche, Häuser und Gehege
# ---------------------------------------------------------------------------

# Feld → Liste, aus der die fremde Nummer stammt
SOURCES = {"domain_id": "domains", "house_id": "houses", "enclosure_id": "enclosure"}

# Zielpfad → Pflichtfelder beim Anlegen, mögliche Verweisfelder
TARGETS = {
    "enclosure_species": ({"species_id": 1}, ["domain_id", "house_id", "enclosure_id"]),
    "enclosures":        ({"species_id": 1}, ["house_id", "enclosure_id"]),
    "enclosure":         ({"name": "Verweistest"}, ["domain_id"]),
    "houses":            ({"name": "Verweistest"}, ["domain_id"]),
    "locations":         ({"name": "Verweistest"}, ["domain_id"]),
}
REFERENCES = [(target, field) for target, (_, fields) in TARGETS.items() for field in fields]


@pytest.mark.parametrize("target,field", REFERENCES)
def test_create_with_foreign_reference(base_url, jwt_headers, test_zoo, foreign_zoo, target, field):
    foreign_id = listing(base_url, jwt_headers, foreign_zoo, SOURCES[field])[0]["id"]
    body = {**TARGETS[target][0], field: foreign_id}
    response = requests.post(f"{base_url}/api/v1/zoos/{test_zoo}/{target}", headers=jwt_headers, json=body)
    assert response.status_code == 400, response.text
    assert field in response.json()["error"]


@pytest.mark.parametrize("target,field", REFERENCES)
def test_update_with_foreign_reference(base_url, jwt_headers, test_zoo, foreign_zoo, target, field):
    foreign_id = listing(base_url, jwt_headers, foreign_zoo, SOURCES[field])[0]["id"]
    # Der ältere Pfad enclosures bearbeitet dieselben Einträge, hat aber keine eigene Liste.
    source = "enclosure_species" if target == "enclosures" else target
    before = listing(base_url, jwt_headers, test_zoo, source)
    if target == "locations":
        created = requests.post(f"{base_url}/api/v1/zoos/{test_zoo}/locations", headers=jwt_headers,
                                json={"name": "Verweistest eigen"})
        assert created.status_code == 201, created.text
        before = listing(base_url, jwt_headers, test_zoo, source)
    response = put(base_url, jwt_headers, test_zoo, target, before[0]["id"], {field: foreign_id})
    assert response.status_code == 400, response.text
    assert listing(base_url, jwt_headers, test_zoo, source) == before


def test_own_reference_is_accepted(base_url, jwt_headers, test_zoo, foreign_zoo):
    domain_id = listing(base_url, jwt_headers, test_zoo, "domains")[0]["id"]
    created = requests.post(f"{base_url}/api/v1/zoos/{test_zoo}/locations", headers=jwt_headers,
                            json={"name": "Eigener Verweis", "domain_id": domain_id})
    assert created.status_code == 201, created.text
    response = put(base_url, jwt_headers, test_zoo, "locations", created.json()["id"],
                   {"domain_id": domain_id})
    assert response.status_code == 200, response.text


def test_location_position_alone(base_url, jwt_headers, test_zoo, foreign_zoo):
    item = listing(base_url, jwt_headers, test_zoo, "locations")[0]
    response = put(base_url, jwt_headers, test_zoo, "locations", item["id"], POSITION)
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# Dateiendung (ZG-0039)
# ---------------------------------------------------------------------------

def test_upload_extension_follows_content(base_url, jwt_headers, test_zoo, foreign_zoo, test_image_bytes):
    house_id = listing(base_url, jwt_headers, test_zoo, "houses")[0]["id"]
    response = requests.post(f"{base_url}/api/v1/media/house/{house_id}", headers=jwt_headers,
                             data={"zoo": test_zoo},
                             files={"file": ("harmlos.html", test_image_bytes, "text/html")})
    assert response.status_code == 201, response.text
    assert response.json()["url"].endswith(".jpg"), response.json()["url"]
