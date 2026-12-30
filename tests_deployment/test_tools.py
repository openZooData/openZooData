"""Wartungsskripte (ZG-0054)."""

import re
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "source"


def versions(installation):
    return installation.query("zoo", "SELECT data_version FROM zoo.zoos ORDER BY id")


def test_check_connections(migrated):
    assert "2 OK, 0 Fehler" in migrated.run("tools/check_connections.py").stdout


def test_command_line_export_raises_data_version(migrated):
    migrated.query("zoo", "INSERT INTO zoo.zoos (id, slug, name, is_active, data_version) "
                          "VALUES (1, 'eins', 'Eins', TRUE, 4)")
    migrated.run("tools/export_sqlite.py", "--zoo", "eins")
    assert versions(migrated) == [(5,)]
    migrated.run("tools/export_sqlite.py", "--zoo", "eins", "--no-version")
    assert versions(migrated) == [(5,)]


def test_taxonomy_ranks_are_corrected(migrated):
    migrated.query("zoo", "INSERT INTO zoo.taxonomy (wikidata_id, rank, name) "
                          "VALUES ('Q1', 'class', 'Familie'), ('Q2', 'class', 'Klasse')")
    migrated.query("zoo", "INSERT INTO zoo.species (german_name, tax_family_id, tax_class_id) "
                          "VALUES ('Tier', 'Q1', 'Q2')")
    sql = (SOURCE / "migrations/zoo/0005_taxonomy_ranks.sql").read_text()
    migrated.query("zoo", sql)
    assert migrated.query("zoo", "SELECT wikidata_id, rank FROM zoo.taxonomy ORDER BY 1") == [
        ("Q1", "family"), ("Q2", "class")]


def test_no_private_address_in_tools():
    for path in [*SOURCE.rglob("*.py"), *SOURCE.rglob("*.sh")]:
        assert not re.search(r"User-Agent[^\n]*@(?!codelab\.cafe)", path.read_text()), path
