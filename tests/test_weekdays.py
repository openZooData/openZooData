"""
Wochentage der Öffnungszeiten: Nummer oder englischer Name hinein, beides
heraus; in der veröffentlichten Datei deutsche Namen und Nummer (ZG-0012).
"""

import gzip
import sqlite3

import pytest
import requests


def url(base_url, zoo):
    return f"{base_url}/api/v1/zoos/{zoo}/opening_hours"


@pytest.mark.parametrize("sent,name,number", [(0, "monday", 0), ("sunday", "sunday", 6), (None, None, None)])
def test_day_accepts_number_and_name(base_url, jwt_headers, test_zoo, sent, name, number):
    body = {"day_of_week": sent, "open_time": "01:00", "close_time": "02:00", "label": "Wochentagtest",
            "valid_from": "2001-01-01", "valid_until": "2001-01-31"}
    created = requests.post(url(base_url, test_zoo), headers=jwt_headers, json=body)
    assert created.status_code == 201, created.text
    entry_id = created.json()["id"]
    try:
        stored = requests.get(f"{url(base_url, test_zoo)}/{entry_id}", headers=jwt_headers).json()
        assert (stored["day_of_week"], stored["day_of_week_id"]) == (name, number)
    finally:
        requests.delete(f"{url(base_url, test_zoo)}/{entry_id}", headers=jwt_headers)


@pytest.mark.parametrize("sent", [7, -1, "Montag", "1", True])
def test_invalid_day(base_url, jwt_headers, test_zoo, sent):
    response = requests.post(url(base_url, test_zoo), headers=jwt_headers,
                             json={"day_of_week": sent, "open_time": "01:00", "close_time": "02:00"})
    assert response.status_code == 400, response.text


def test_published_file_has_german_names_numbers_and_every_day(
        base_url, jwt_headers, app_token_headers, test_zoo, tmp_path):
    rows = requests.get(url(base_url, test_zoo), headers=jwt_headers).json()
    if not any(row["day_of_week"] is None for row in rows):
        pytest.skip("Testzoo braucht einen täglichen Eintrag")
    published = requests.post(f"{base_url}/api/v1/zoos/{test_zoo}/publish", headers=jwt_headers)
    assert published.status_code == 200, published.text
    download = requests.get(f"{base_url}/db/{test_zoo}", headers=app_token_headers)
    assert download.status_code == 200, download.text
    content = download.content
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    path = tmp_path / "zoo.sqlite"
    path.write_bytes(content)
    with sqlite3.connect(path) as db:
        days = db.execute("SELECT day_of_week_id, day_of_week, open_time FROM zoo_opening_hours "
                          "WHERE valid_from IS NULL ORDER BY day_of_week_id").fetchall()
    names = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    assert [(number, name) for number, name, _ in days] == list(enumerate(names))
    # Der eigene Montag hat Vorrang vor dem täglichen Eintrag.
    assert days[0][2] != days[1][2]
