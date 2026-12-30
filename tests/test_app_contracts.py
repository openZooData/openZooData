"""Zusammenspiel mit den Apps: Feedback der installierten ZooMap (ZG-0045),
Gehege-Daten für ZooCreator (ZG-0042)."""

import uuid

import requests


def app_headers(base_url):
    # Eigenes Token je Meldung: der Server begrenzt auf 2 je Minute und Token.
    response = requests.post(f"{base_url}/api/v1/auth/app_register", json={"device_id": str(uuid.uuid4())})
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['app_token']}"}


def entry(base_url, jwt_headers, zoo):
    """Ein Tiereintrag mit Gehege."""
    rows = requests.get(f"{base_url}/api/v1/zoos/{zoo}/enclosure_species", headers=jwt_headers).json()
    return next(row for row in rows if row["enclosure_id"])


def report(base_url, zoo, **body):
    return requests.post(f"{base_url}/api/v1/zoos/{zoo}/feedback", headers=app_headers(base_url),
                         json={"feedback_type_id": 1, "contributor_id": str(uuid.uuid4()),
                               "value_time": "11:00", **body})


def test_report_with_enclosure_only(base_url, jwt_headers, test_zoo):
    row = entry(base_url, jwt_headers, test_zoo)
    response = report(base_url, test_zoo, enclosure_id=row["enclosure_id"])
    assert response.status_code == 201, response.text
    stored = requests.get(f"{base_url}/api/v1/zoos/{test_zoo}/feedback/{response.json()['id']}",
                          headers=jwt_headers).json()
    assert stored["enclosure_id"] == row["enclosure_id"]
    assert stored["enclosure_name"] == row["enclosure_name"]


def test_report_with_unknown_enclosure(base_url, test_zoo):
    assert report(base_url, test_zoo, enclosure_id=999999).status_code == 400
    assert report(base_url, test_zoo, enclosure_id=0).status_code == 400


def test_enclosure_detail_is_complete_and_saving_keeps_note(base_url, jwt_headers, test_zoo):
    row = entry(base_url, jwt_headers, test_zoo)
    es_url = f"{base_url}/api/v1/zoos/{test_zoo}/enclosure_species/{row['id']}"
    created = requests.post(f"{es_url}/feeding_times", headers=jwt_headers,
                            json={"feeding_time": "06:15", "day_of_week": 2, "note": "bleibt"})
    assert created.status_code == 201, created.text

    detail = requests.get(f"{base_url}/api/v1/zoos/{test_zoo}/enclosure/{row['enclosure_id']}",
                          headers=jwt_headers).json()
    species = next(item for item in detail["species"] if item["id"] == row["id"])
    assert species["domain_id"] == row["domain_id"]
    assert species["enclosure_id"] == row["enclosure_id"]
    assert "06:15:00" in species["feeding_times"]

    saved = requests.put(es_url, headers=jwt_headers,
                         json={"feeding_times": species["feeding_times"] + ["07:45"]})
    assert saved.status_code == 200, saved.text
    times = requests.get(f"{es_url}/feeding_times", headers=jwt_headers).json()
    kept = next(item for item in times if item["feeding_time"] == "06:15:00")
    assert (kept["day_of_week"], kept["note"]) == (2, "bleibt")
    assert any(item["feeding_time"] == "07:45:00" for item in times)

    requests.put(es_url, headers=jwt_headers, json={"feeding_times": row["feeding_times"] or []})
