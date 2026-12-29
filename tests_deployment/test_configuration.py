"""Specs: openzoodata/deployment (Konfiguration und Verhalten des Servers)."""

import gzip
import shutil
import stat

import pytest
import requests

from server import create_admin, running

ZOO_SQL = """
    INSERT INTO zoo.zoos (slug, name, is_active) VALUES ('testzoo', 'Testzoo', TRUE) RETURNING id
"""


def add_zoo(installation):
    return installation.query("zoo", ZOO_SQL)[0][0]


def test_starts_from_environment_alone(migrated):
    with running(migrated) as server:
        assert requests.get(f"{server.url}/status", timeout=5).status_code == 200


def test_start_names_all_missing_variables(migrated):
    env = {k: v for k, v in migrated.env.items() if k not in ("JWT_SECRET", "AUTH_PASSWORD")}
    migrated.env = env
    with pytest.raises(AssertionError) as error, running(migrated):
        pass
    assert "Fehlende Umgebungsvariablen: AUTH_PASSWORD, JWT_SECRET" in str(error.value)


def test_runs_without_write_access_and_logs_to_output(migrated, tmp_path):
    locked = tmp_path / "locked"
    shutil.copytree(migrated.source, locked)
    for path in [locked, *locked.rglob("*")]:
        path.chmod(path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    try:
        with running(migrated, source=locked, cwd=locked,
                     env={"PYTHONDONTWRITEBYTECODE": "1"}) as server:
            for _ in range(11):
                server.app_token()
            assert "Rate Limit überschritten" in server.output()
        assert not (locked / "flask-error.log").exists()
    finally:
        for path in [locked, *locked.rglob("*")]:
            path.chmod(path.stat().st_mode | stat.S_IWUSR)


def test_publish_and_download_use_configured_directory(migrated, tmp_path):
    add_zoo(migrated)
    create_admin(migrated)
    target = tmp_path / "veroeffentlicht"
    with running(migrated, env={"SQLITE_DIR": str(target)}) as server:
        published = requests.post(f"{server.url}/api/v1/zoos/testzoo/publish",
                                  headers=server.admin_headers(), timeout=60)
        assert published.status_code == 200, published.text + server.output()
        assert (target / "testzoo.sqlite.gz").is_file()
        assert not (migrated.root / "home" / "sqlite").exists()

        token = server.app_token().json()["app_token"]
        download = requests.get(f"{server.url}/db/testzoo",
                                headers={"Authorization": f"Bearer {token}"}, timeout=10)
        assert download.status_code == 200
        assert gzip.decompress(download.content).startswith(b"SQLite format 3")


@pytest.mark.parametrize("proxies, expected", [(0, 429), (1, 201)])
def test_forwarded_address_only_from_configured_proxy(migrated, proxies, expected):
    with running(migrated, env={"TRUSTED_PROXIES": str(proxies)}) as server:
        codes = [server.app_token({"X-Forwarded-For": f"203.0.113.{i}"}).status_code
                 for i in range(11)]
    assert codes[-1] == expected, codes


def test_without_openai_key_and_smtp(migrated):
    create_admin(migrated)
    with running(migrated) as server:
        created = requests.post(f"{server.url}/api/v1/species", headers=server.admin_headers(),
                                json={"german_name": "Testtier", "latin_name": "Animal probans"},
                                timeout=30)
        assert created.status_code == 201, created.text
        reset = requests.post(f"{server.url}/api/v1/auth/password-reset/request",
                              json={"email": "admin@example.test"}, timeout=30)
        assert reset.status_code == 200, reset.text
        output = server.output()
    assert "SMTP nicht konfiguriert" in output
    assert "openai" not in output.lower()
    assert migrated.query("zoo", "SELECT count(*) FROM zoo.species_texts WHERE de IS NOT NULL") == [(0,)]


@pytest.mark.parametrize("script", ["tools/generate_species_icons.py"])
def test_ai_scripts_stop_before_calling_openai(migrated, script):
    result = migrated.run(script, check=False)
    assert result.returncode != 0
    assert "OPENAI_API_KEY" in result.stderr


def test_feedback_aggregation_counts_and_deletes(migrated):
    zoo_id = add_zoo(migrated)
    species = migrated.query("zoo", """
        INSERT INTO zoo.species (german_name, latin_name) VALUES ('Testtier', 'Animal probans')
        RETURNING id""")[0][0]
    text = migrated.query("zoo", """
        INSERT INTO zoo.species_texts (species_id, field) VALUES (%s, 'description') RETURNING id""",
                          (species,))[0][0]
    for type_id in (9, 9, 10):
        migrated.query("zoo", """
            INSERT INTO zoo.feedback (zoo_id, feedback_type_id, contributor_id, value_enrichment_text_id)
            VALUES (%s, %s, gen_random_uuid(), %s)""", (zoo_id, type_id, text))
    migrated.run("tools/feedback_aggregate.py")
    assert migrated.query("zoo", "SELECT helpful_count, excellent_count FROM zoo.species_texts WHERE id = %s",
                          (text,)) == [(2, 1)]
    assert migrated.query("zoo", "SELECT count(*) FROM zoo.feedback") == [(0,)]


def test_first_admin_only_when_no_user_exists(migrated):
    missing = create_admin(migrated, email="", password="", check=False)
    assert missing.returncode == 1 and "ADMIN_EMAIL" in missing.stderr
    create_admin(migrated)
    before = migrated.query("auth", "SELECT email, password_hash FROM auth.users")
    create_admin(migrated, email="zweiter@example.test")
    assert migrated.query("auth", "SELECT email, password_hash FROM auth.users") == before
    with running(migrated) as server:
        assert server.admin_headers()
