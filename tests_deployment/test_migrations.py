"""Specs: openzoodata/database-migrations."""

import shutil


def versions(installation, db):
    return installation.query(db, "SELECT version FROM public.schema_migrations ORDER BY 1")


def test_empty_databases_get_structure_and_master_data(migrated):
    assert versions(migrated, "zoo") == [(1,), (2,)]
    assert versions(migrated, "auth") == [(1,), (2,)]
    counts = migrated.query("zoo", """
        SELECT (SELECT count(*) FROM zoo.feedback_types),
               (SELECT count(*) FROM zoo.location_types),
               (SELECT count(*) FROM zoo.translations)""")
    assert counts == [(10, 20, 30)]
    assert migrated.query("auth", "SELECT count(*) FROM auth.audit_target_types") == [(15,)]


def test_second_run_changes_nothing(migrated):
    before = migrated.query("zoo", "SELECT * FROM public.schema_migrations ORDER BY 1")
    output = migrated.run("tools/migrate.py").stdout
    assert "angewendet" not in output
    assert migrated.query("zoo", "SELECT * FROM public.schema_migrations ORDER BY 1") == before


def test_failed_step_is_rolled_back_and_not_recorded(migrated, tmp_path):
    custom = tmp_path / "migrations"
    shutil.copytree(migrated.source / "migrations", custom)
    (custom / "zoo" / "0003_broken.sql").write_text(
        "CREATE TABLE zoo.half_done (id int);\nSELECT * FROM zoo.gibt_es_nicht;\n")
    (custom / "zoo" / "0004_later.sql").write_text("CREATE TABLE zoo.later (id int);\n")
    result = migrated.run("tools/migrate.py", env={"MIGRATIONS_DIR": str(custom)}, check=False)
    assert result.returncode == 1
    assert "0003_broken.sql" in result.stderr
    assert versions(migrated, "zoo") == [(1,), (2,)]
    assert migrated.query("zoo", "SELECT to_regclass('zoo.half_done'), to_regclass('zoo.later')") == [(None, None)]


def test_database_with_tables_but_no_version_is_left_alone(installation):
    installation.query("zoo", "CREATE TABLE public.fremd (id int)")
    result = installation.run("tools/migrate.py", check=False)
    assert result.returncode == 1
    assert "adopt" in result.stderr
    assert installation.query("zoo", "SELECT to_regclass('public.schema_migrations')") == [(None,)]


def _forget_versions(installation):
    for db in ("zoo", "auth"):
        installation.query(db, "DROP TABLE public.schema_migrations")


def test_adopt_matching_structure_keeps_content(migrated):
    _forget_versions(migrated)
    migrated.query("zoo", "UPDATE zoo.feedback_types SET label_de = 'eigener Inhalt' WHERE id = 1")
    migrated.run("tools/migrate.py", "adopt")
    assert versions(migrated, "zoo") == [(1,), (2,)]
    assert versions(migrated, "auth") == [(1,), (2,)]
    assert migrated.query("zoo", "SELECT label_de FROM zoo.feedback_types WHERE id = 1") == [("eigener Inhalt",)]
    assert "angewendet" not in migrated.run("tools/migrate.py").stdout


def test_adopt_refuses_different_structure_and_marks_neither(migrated):
    _forget_versions(migrated)
    migrated.query("auth", "ALTER TABLE auth.users ADD COLUMN extra text")
    result = migrated.run("tools/migrate.py", "adopt", check=False)
    assert result.returncode == 1
    assert "auth.users.extra" in result.stderr
    for db in ("zoo", "auth"):
        assert migrated.query(db, "SELECT to_regclass('public.schema_migrations')") == [(None,)]


def test_unreachable_database_is_named(installation):
    result = installation.run("tools/migrate.py",
                              env={"AUTH_PORT": "1", "DB_WAIT_SECONDS": "1"}, check=False)
    assert result.returncode == 1
    assert "auth-Datenbank nicht erreichbar" in result.stderr


def test_adopt_accepts_equivalent_check_spellings(source_copy, monkeypatch):
    """Schreibweise der gewachsenen gegenüber der neu eingelesenen Datenbank."""
    monkeypatch.syspath_prepend(str(source_copy / "tools"))
    monkeypatch.syspath_prepend(str(source_copy))
    import migrate

    grown = ("Constraint auth.t.c CHECK (((role)::text = ANY ((ARRAY['a'::character varying, "
             "'b'::character varying])::text[])))")
    fresh = ("Constraint auth.t.c CHECK (((role)::text = ANY (ARRAY[('a'::character varying)::text, "
             "('b'::character varying)::text])))")
    other = fresh.replace("'b'", "'x'")
    assert migrate.normalize(grown) == migrate.normalize(fresh)
    assert migrate.normalize(grown) != migrate.normalize(other)
