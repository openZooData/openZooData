"""
Tests für Container-Betrieb und Migrationen. Sie brauchen eine Wegwerf-Datenbank:

    docker run -d --name ozd-testdb -e POSTGRES_PASSWORD=<pw> -p 127.0.0.1:55433:5432 postgres:18
    OZD_TEST_PG_ADMIN="host=127.0.0.1 port=55433 user=postgres password=<pw>" pytest tests_deployment

Jeder Test legt eigene Datenbanken an und löscht sie wieder. Die Verbindung
darf nie auf eine Datenbank mit echten Daten zeigen.

Die Programme laufen aus einer Kopie von source/ ohne .env-Dateien und mit
leerem HOME, damit keine lokalen Zugangsdaten in die Tests gelangen.
"""

import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import psycopg2
import pytest
from psycopg2.extensions import parse_dsn

REPO = Path(__file__).resolve().parent.parent


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    # Damit Fixtures beim Aufräumen wissen, ob der Test gescheitert ist.
    report = yield
    if report.when == "call":
        item.failed = report.failed
    return report


@pytest.fixture(scope="session")
def admin_dsn():
    dsn = os.environ.get("OZD_TEST_PG_ADMIN")
    if not dsn:
        pytest.skip("OZD_TEST_PG_ADMIN nicht gesetzt")
    return parse_dsn(dsn)


@pytest.fixture(scope="session")
def source_copy(tmp_path_factory):
    target = tmp_path_factory.mktemp("app") / "source"
    shutil.copytree(REPO / "source", target,
                    ignore=shutil.ignore_patterns(".env*", "__pycache__", "*.log"))
    return target


def _admin(dsn, *statements):
    conn = psycopg2.connect(**{**dsn, "dbname": "postgres"})
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            for statement, params in statements:
                cur.execute(statement, params)
    finally:
        conn.close()


class Installation:
    """Ein Paar leerer Datenbanken mit eigener Rolle ohne Superuser-Rechte."""

    def __init__(self, dsn, source, root):
        self.dsn, self.source, self.root = dsn, source, root
        token = uuid.uuid4().hex[:10]
        self.role, self.password = f"ozd_{token}", uuid.uuid4().hex
        self.names = {"zoo": f"zoo_{token}", "auth": f"auth_{token}"}
        _admin(dsn, (f"CREATE ROLE {self.role} LOGIN PASSWORD %s", (self.password,)),
               *[(f"CREATE DATABASE {name} OWNER {self.role}", None) for name in self.names.values()])
        home = root / "home"
        home.mkdir()
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(home),
            "SQLITE_DIR": str(root / "sqlite"), "STORAGE_DIR": str(root / "media"),
            "JWT_SECRET": uuid.uuid4().hex * 2, "HEALTH_CHECK_KEY": uuid.uuid4().hex * 2,
            "PUBLIC_BASE_URL": "http://127.0.0.1:5001", "DB_WAIT_SECONDS": "5",
        }
        for prefix, db in (("PG", "zoo"), ("AUTH", "auth")):
            self.env.update({
                f"{prefix}_HOST": dsn.get("host", "127.0.0.1"),
                f"{prefix}_PORT": str(dsn.get("port", "5432")),
                f"{prefix}_USER": self.role,
                f"{prefix}_PASSWORD": self.password,
                f"{prefix}_NAME": self.names[db],
            })

    def run(self, script, *args, env=None, check=True):
        result = subprocess.run(
            [sys.executable, str(self.source / script), *args],
            env={**self.env, **(env or {})}, cwd=self.root,
            capture_output=True, text=True, timeout=600,
        )
        if check and result.returncode != 0:
            raise AssertionError(f"{script} {args}:\n{result.stdout}\n{result.stderr}")
        return result

    def query(self, db, sql, params=None):
        conn = psycopg2.connect(host=self.env["PG_HOST"], port=self.env["PG_PORT"],
                                user=self.role, password=self.password, dbname=self.names[db])
        try:
            with conn, conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall() if cur.description else None
        finally:
            conn.close()

    def drop(self):
        _admin(self.dsn,
               *[(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)", None) for name in self.names.values()],
               (f"DROP ROLE IF EXISTS {self.role}", None))


@pytest.fixture
def make_installation(admin_dsn, source_copy, tmp_path):
    created = []

    def factory():
        root = tmp_path / f"inst{len(created)}"
        root.mkdir()
        created.append(Installation(admin_dsn, source_copy, root))
        return created[-1]

    yield factory
    for installation in created:
        installation.drop()


@pytest.fixture
def installation(make_installation):
    return make_installation()


@pytest.fixture
def migrated(installation):
    installation.run("tools/migrate.py")
    return installation
