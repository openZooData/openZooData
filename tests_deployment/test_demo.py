"""Specs: openzoodata/deployment (Demo-Paket)."""

import json
import zipfile

import requests

from server import create_admin, running


def fill(installation):
    """Zwei Zoos, damit die Auswahl geprüft werden kann, samt Feedback und Benutzer."""
    create_admin(installation)
    installation.query("zoo", """
        INSERT INTO zoo.zoos (id, slug, name, email) VALUES
            (7, 'demo', 'Demozoo', 'person@example.test'), (8, 'anderer', 'Anderer Zoo', NULL);
        INSERT INTO zoo.species (id, german_name, latin_name) VALUES
            (21, 'Testtier', 'Animal probans'), (22, 'Fremdtier', 'Animal alienum');
        INSERT INTO zoo.taxonomy (id, wikidata_id, rank, name) VALUES
            (71, 'Q25265', 'family', 'Felidae'), (72, 'Q99999', 'family', 'Fremde');
        UPDATE zoo.species SET tax_family_id = 'Q25265' WHERE id = 21;
        INSERT INTO zoo.species_texts (id, species_id, field, de, helpful_count)
            VALUES (31, 21, 'description', 'Text', 5);
        INSERT INTO zoo.translations (entity_type, entity_id, de) VALUES ('species', 21, 'Testtier');
        INSERT INTO zoo.media (id, zoo_id, filename, storage_path, entity_type, entity_id) VALUES
            (41, NULL, 'tier.png', 'species/', 'species', 21),
            (42, 7, 'zoo.png', 'zoo/demo/zoo/zoo.png', 'zoo', 7),
            (43, 8, 'fremd.png', 'zoo/anderer/', 'zoo', 8);
        UPDATE zoo.zoos SET icon_media_id = 42 WHERE id = 7;
        UPDATE zoo.species SET icon_media_id = 41 WHERE id = 21;
        INSERT INTO zoo.domains (id, zoo_id, name) VALUES (51, 7, 'Afrika');
        INSERT INTO zoo.enclosure_species (id, zoo_id, species_id, domain_id) VALUES
            (61, 7, 21, 51), (62, 8, 22, NULL);
        INSERT INTO zoo.domains (id, zoo_id, name) VALUES (52, 8, 'Fremder Bereich');
        INSERT INTO zoo.enclosure_species (id, zoo_id, species_id, domain_id) VALUES (63, 7, 21, 52);
        INSERT INTO zoo.feeding_times (species_id, feeding_time, enclosure_species_id) VALUES (21, '11:00', 61);
        INSERT INTO zoo.geo_points (entity_type, entity_id, latitude, longitude) VALUES
            ('enclosure_species', 61, 52.0, 7.0), ('enclosure_species', 62, 1.0, 1.0);
        INSERT INTO zoo.feedback (zoo_id, feedback_type_id, contributor_id)
            VALUES (7, 1, '11111111-2222-4333-8444-555555555555');
    """)
    for name in ("species/tier.png", "zoo/demo/zoo/zoo.png", "zoo/anderer/fremd.png"):
        (installation.root / "media" / name).parent.mkdir(parents=True, exist_ok=True)
        (installation.root / "media" / name).write_bytes(name.encode())


def test_package_contains_one_zoo_without_personal_data(migrated, tmp_path):
    fill(migrated)
    package = tmp_path / "demo.zip"
    output = migrated.run("tools/demo_export.py", "--zoo", "demo", "--out", str(package)).stdout
    assert "enclosure_species 63: domain_id 52" in output
    with zipfile.ZipFile(package) as archive:
        content = archive.read("data.json").decode()
        files = sorted(n for n in archive.namelist() if n.startswith("media/"))
    tables = json.loads(content)["tables"]
    assert files == ["media/species/tier.png", "media/zoo/demo/zoo/zoo.png"]
    assert [z["slug"] for z in tables["zoos"]] == ["demo"]
    assert [s["id"] for s in tables["species"]] == [21]
    assert "feedback" not in tables
    assert {e["id"]: e["domain_id"] for e in tables["enclosure_species"]} == {61: 51, 63: None}
    assert [t["name"] for t in tables["taxonomy"]] == ["Felidae"]
    for secret in ("person@example.test", "admin@example.test", "password",
                   "11111111-2222-4333-8444-555555555555", "Fremdtier"):
        assert secret not in content
    assert tables["species_texts"][0]["helpful_count"] == 0


def test_load_into_empty_installation_and_publish(make_installation, tmp_path):
    source = make_installation()
    source.run("tools/migrate.py")
    fill(source)
    package = tmp_path / "demo.zip"
    source.run("tools/demo_export.py", "--zoo", "demo", "--out", str(package))

    target = make_installation()
    target.run("tools/migrate.py")
    create_admin(target)
    target.run("tools/demo_load.py", str(package))
    assert target.query("zoo", "SELECT slug, icon_media_id FROM zoo.zoos") == [("demo", 42)]
    assert target.query("zoo", "SELECT icon_media_id FROM zoo.species") == [(41,)]
    assert (target.root / "media/species/tier.png").read_bytes() == b"species/tier.png"
    # Neue Einträge dürfen nicht mit übernommenen IDs zusammenstoßen.
    assert target.query("zoo", "INSERT INTO zoo.domains (zoo_id, name) VALUES (7, 'Neu') RETURNING id")[0][0] > 51

    with running(target) as server:
        published = requests.post(f"{server.url}/api/v1/zoos/demo/publish",
                                  headers=server.admin_headers(), timeout=60)
        assert published.status_code == 200, published.text + server.output()

    again = target.run("tools/demo_load.py", str(package), check=False)
    assert again.returncode == 1 and "nichts geladen" in again.stderr
