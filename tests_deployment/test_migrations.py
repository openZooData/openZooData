"""Specs: openzoodata/database-migrations."""

import shutil


def versions(installation, db):
    return installation.query(db, "SELECT version FROM public.schema_migrations ORDER BY 1")


def test_empty_databases_get_structure_and_master_data(migrated):
    assert versions(migrated, "zoo") == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,)]
    assert versions(migrated, "auth") == [(1,), (2,), (3,)]
    counts = migrated.query("zoo", """
        SELECT (SELECT count(*) FROM zoo.feedback_types),
               (SELECT count(*) FROM zoo.location_types),
               (SELECT count(*) FROM zoo.translations)""")
    assert counts == [(10, 20, 30)]
    assert migrated.query("auth", "SELECT count(*) FROM auth.audit_target_types") == [(16,)]


def test_second_run_changes_nothing(migrated):
    before = migrated.query("zoo", "SELECT * FROM public.schema_migrations ORDER BY 1")
    output = migrated.run("tools/migrate.py").stdout
    assert "angewendet" not in output
    assert migrated.query("zoo", "SELECT * FROM public.schema_migrations ORDER BY 1") == before


def test_failed_step_is_rolled_back_and_not_recorded(migrated, tmp_path):
    custom = tmp_path / "migrations"
    shutil.copytree(migrated.source / "migrations", custom)
    (custom / "zoo" / "0097_broken.sql").write_text(
        "CREATE TABLE zoo.half_done (id int);\nSELECT * FROM zoo.gibt_es_nicht;\n")
    (custom / "zoo" / "0098_later.sql").write_text("CREATE TABLE zoo.later (id int);\n")
    result = migrated.run("tools/migrate.py", env={"MIGRATIONS_DIR": str(custom)}, check=False)
    assert result.returncode == 1
    assert "0097_broken.sql" in result.stderr
    assert versions(migrated, "zoo") == [(1,), (2,), (3,), (4,), (5,), (6,), (7,), (8,), (9,)]
    assert migrated.query("zoo", "SELECT to_regclass('zoo.half_done'), to_regclass('zoo.later')") == [(None, None)]


def test_database_with_tables_but_no_version_is_left_alone(installation):
    installation.query("zoo", "CREATE TABLE public.fremd (id int)")
    result = installation.run("tools/migrate.py", check=False)
    assert result.returncode == 1
    assert "adopt" in result.stderr
    assert installation.query("zoo", "SELECT to_regclass('public.schema_migrations')") == [(None,)]


def _baseline_only(installation, tmp_path):
    """Datenbanken im Ausgangsstand, wie gewachsene Installationen sie haben."""
    custom = tmp_path / "baseline"
    shutil.copytree(installation.source / "migrations", custom)
    for path in custom.glob("*/*.sql"):
        if int(path.name.split("_")[0]) > 2:
            path.unlink()
    installation.run("tools/migrate.py", env={"MIGRATIONS_DIR": str(custom)})


def _forget_versions(installation):
    for db in ("zoo", "auth"):
        installation.query(db, "DROP TABLE public.schema_migrations")


def test_adopt_matching_structure_keeps_content(installation, tmp_path):
    _baseline_only(installation, tmp_path)
    _forget_versions(installation)
    installation.query("zoo", "UPDATE zoo.feedback_types SET label_de = 'eigener Inhalt' WHERE id = 1")
    installation.run("tools/migrate.py", "adopt")
    assert versions(installation, "zoo") == [(1,), (2,)]
    assert versions(installation, "auth") == [(1,), (2,)]
    # Danach laufen die späteren Schritte ganz normal.
    assert "0003_weekday_ids.sql angewendet" in installation.run("tools/migrate.py").stdout
    assert installation.query("zoo", "SELECT label_de FROM zoo.feedback_types WHERE id = 1") == [("eigener Inhalt",)]


def test_adopt_refuses_different_structure_and_marks_neither(installation, tmp_path):
    _baseline_only(installation, tmp_path)
    _forget_versions(installation)
    installation.query("auth", "ALTER TABLE auth.users ADD COLUMN extra text")
    result = installation.run("tools/migrate.py", "adopt", check=False)
    assert result.returncode == 1
    assert "auth.users.extra" in result.stderr
    for db in ("zoo", "auth"):
        assert installation.query(db, "SELECT to_regclass('public.schema_migrations')") == [(None,)]


def _zoo_with_hours(installation, tmp_path, *days):
    _baseline_only(installation, tmp_path)
    installation.query("zoo", "INSERT INTO zoo.zoos (id, slug, name) VALUES (1, 'z', 'Z')")
    for number, day in enumerate(days, 1):
        # Verschiedene Zeiträume, damit keine zwei Einträge als doppelt gelten.
        installation.query("zoo", "INSERT INTO zoo.zoo_opening_hours (zoo_id, day_of_week, valid_from) "
                                  f"VALUES (1, {'NULL' if day is None else repr(day)}, '2027-01-{number:02d}')")


def test_weekday_names_become_numbers(installation, tmp_path):
    _zoo_with_hours(installation, tmp_path, "monday", "Sonntag", "3", "", None)
    installation.run("tools/migrate.py")
    assert installation.query("zoo", "SELECT day_of_week FROM zoo.zoo_opening_hours ORDER BY id") == [
        (0,), (6,), (3,), (None,), (None,)]


def test_unknown_weekday_stops_migration_without_change(installation, tmp_path):
    _zoo_with_hours(installation, tmp_path, "monday", "Feiertag")
    result = installation.run("tools/migrate.py", check=False)
    assert result.returncode == 1
    assert "0003_weekday_ids.sql" in result.stderr
    assert installation.query("zoo", "SELECT day_of_week FROM zoo.zoo_opening_hours ORDER BY id") == [
        ("monday",), ("Feiertag",)]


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
