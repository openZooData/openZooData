"""Specs: openzoodata/deployment (geplante Läufe und Backup)."""

import shutil
from datetime import datetime, timedelta

import pytest


@pytest.fixture
def scheduler(source_copy, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(source_copy / "tools"))
    monkeypatch.syspath_prepend(str(source_copy))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backup"))
    import scheduler
    started = []
    monkeypatch.setattr(scheduler, "run", started.append)
    return scheduler, started


@pytest.mark.parametrize("key, expected", [("", []), ("sk-test", ["check_translations_cron.py"])])
def test_translation_check_only_with_key(scheduler, monkeypatch, key, expected):
    module, started = scheduler
    monkeypatch.setenv("OPENAI_API_KEY_1", key)
    module.check_translations()
    assert started == expected


def test_daily_jobs_and_schedule(scheduler):
    module, started = scheduler
    module.daily()
    assert started == ["feedback_aggregate.py", "audit_anonymize_ips.py", "backup.py"]
    noon = datetime(2026, 1, 1, 12, 0)
    assert module.next_daily(noon, "03:00") == datetime(2026, 1, 2, 3, 0)
    assert module.next_daily(noon, "13:30") == datetime(2026, 1, 1, 13, 30)
    assert module.daily_is_overdue(datetime.now())
    (module.backup.backup_root() / "20260101-030000").mkdir(parents=True)
    assert not module.daily_is_overdue(datetime.now())
    assert module.daily_is_overdue(datetime.now() + timedelta(hours=25))


@pytest.fixture
def pg_tools():
    if not shutil.which("pg_dump"):
        pytest.skip("pg_dump 18 nicht im PATH")


def test_backup_restores_into_empty_installation(make_installation, tmp_path, pg_tools):
    old = make_installation()
    old.run("tools/migrate.py")
    old.run("tools/create_admin.py", env={"ADMIN_EMAIL": "admin@example.test",
                                          "ADMIN_PASSWORD": "ein-langes-Passwort"})
    old.query("zoo", "INSERT INTO zoo.zoos (slug, name) VALUES ('testzoo', 'Testzoo')")
    for name in ("media/species/tier.png", "sqlite/testzoo.sqlite.gz"):
        (old.root / name).parent.mkdir(parents=True, exist_ok=True)
        (old.root / name).write_bytes(name.encode())
    backups = tmp_path / "backups"
    old.run("tools/backup.py", env={"BACKUP_DIR": str(backups)})
    [created] = list(backups.iterdir())

    new = make_installation()
    new.run("tools/migrate.py")
    new.run("tools/restore.py", created.name, env={"BACKUP_DIR": str(backups)})
    assert new.query("zoo", "SELECT slug FROM zoo.zoos") == [("testzoo",)]
    assert new.query("auth", "SELECT email FROM auth.users") == [("admin@example.test",)]
    assert new.query("zoo", "SELECT count(*) FROM zoo.feedback_types") == [(10,)]
    assert (new.root / "media/species/tier.png").read_bytes() == b"media/species/tier.png"
    assert (new.root / "sqlite/testzoo.sqlite.gz").is_file()
    assert "angewendet" not in new.run("tools/migrate.py").stdout

    again = new.run("tools/restore.py", created.name, env={"BACKUP_DIR": str(backups)}, check=False)
    assert again.returncode == 1 and "bereits Zoos" in again.stderr


def test_old_backups_are_removed(migrated, tmp_path, pg_tools):
    env = {"BACKUP_DIR": str(tmp_path / "backups"), "BACKUP_KEEP": "2"}
    for _ in range(3):
        migrated.run("tools/backup.py", env=env)
    assert len(list((tmp_path / "backups").iterdir())) == 2


@pytest.mark.parametrize("host, calls", [("", 0), ("www.example.org", 1)])
def test_publishing_only_with_target(scheduler, monkeypatch, host, calls):
    """Specs: openzoodata/static-delivery."""
    module, _ = scheduler
    started = []
    monkeypatch.setattr(module.subprocess, "run", started.append)
    monkeypatch.setenv("PUBLISH_SFTP_HOST", host)
    module.publish_public()
    assert len(started) == calls
