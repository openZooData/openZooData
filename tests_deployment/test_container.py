"""
Specs: openzoodata/deployment, Ende-zu-Ende mit Docker Compose.

    OZD_TEST_DOCKER=1 pytest tests_deployment/test_container.py

Jeder Test nutzt eigene Compose-Projekte und entfernt sie samt Volumes.
"""

import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest
import requests

from server import free_port

REPO = Path(__file__).resolve().parent.parent
COMPOSE_FILE = REPO / "docker" / "compose.yaml"
# Nur das Nötige: Variablen der Shell hätten Vorrang vor der .env der Tests.
CLEAN_ENV = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG") if k in os.environ}
ADMIN = "admin@example.test"
# Eigener Name und eigenes Image, damit eine laufende Installation unberührt bleibt.
PREFIX = os.environ.get("OZD_TEST_PREFIX", "ozdtest")
IMAGE = "openzoodata:test"

pytestmark = pytest.mark.skipif(not os.environ.get("OZD_TEST_DOCKER"), reason="OZD_TEST_DOCKER nicht gesetzt")


def sh(*args, check=True, timeout=900):
    result = subprocess.run(args, env=CLEAN_ENV, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode != 0:
        raise AssertionError(f"{' '.join(args)}\n{result.stdout}\n{result.stderr}")
    return result


class Stack:
    def __init__(self, root, scheme="http", setup_args=(), extra=None, overrides=()):
        self.project = f"{PREFIX}{uuid.uuid4().hex[:8]}"
        self.port = free_port()
        self.url = f"{scheme}://localhost:{self.port}"
        root.mkdir()
        shutil.copy(REPO / "docker" / "setup.sh", root)
        sh(str(root / "setup.sh"), ADMIN, self.url, *setup_args)
        self.env_file = root / ".env"
        self.settings = dict(line.split("=", 1) for line in self.env_file.read_text().splitlines())
        port_key = "HTTPS_PORT" if scheme == "https" else "APP_PORT"
        # Muss sich vom Port der API unterscheiden.
        while (config_port := free_port()) == self.port:
            pass
        self.config_port = config_port
        self.settings.update({port_key: str(self.port), "HTTP_PORT": str(free_port()),
                              "CONFIG_PORT": str(self.config_port),
                              "OZD_IMAGE": IMAGE, **(extra or {})})
        if scheme == "https":
            self.settings["APP_PORT"] = str(free_port())
        self.files = [COMPOSE_FILE, *overrides]
        self.write()

    def write(self):
        self.env_file.write_text("".join(f"{k}={v}\n" for k, v in self.settings.items()))

    def compose(self, *args, **kwargs):
        files = [part for f in self.files for part in ("-f", str(f))]
        return sh("docker", "compose", "-p", self.project, *files,
                  "--env-file", str(self.env_file), *args, **kwargs)

    def up(self):
        self.compose("up", "-d", "--wait", "--wait-timeout", "240")

    def login(self, verify=True):
        response = requests.post(f"{self.url}/api/v1/auth/login", verify=verify, timeout=20,
                                 json={"email": ADMIN, "password": self.settings["ADMIN_PASSWORD"]})
        assert response.status_code == 200, response.text
        assert response.json()["must_change_password"] is False
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    def sql(self, statement):
        return self.compose("exec", "-T", "db", "psql", "-U", "postgres", "-d", "ozd_zoo",
                            "-tAc", statement).stdout.strip()

    def add_zoo(self):
        self.sql("INSERT INTO zoo.zoos (slug, name, is_active) VALUES ('testzoo', 'Testzoo', TRUE)")

    def publish(self, timeout=120):
        return requests.post(f"{self.url}/api/v1/zoos/testzoo/publish",
                             headers=self.login(), timeout=timeout)

    def download(self):
        token = requests.post(f"{self.url}/api/v1/auth/app_register", timeout=10,
                              json={"device_id": str(uuid.uuid4())}).json()["app_token"]
        return requests.get(f"{self.url}/db/testzoo", headers={"Authorization": f"Bearer {token}"}, timeout=20)


@pytest.fixture
def stacks(tmp_path, request):
    created = []

    def factory(**kwargs):
        created.append(Stack(tmp_path / f"stack{len(created)}", **kwargs))
        return created[-1]

    yield factory
    for stack in created:
        if getattr(request.node, "failed", True):
            logs = REPO / "test-logs"
            logs.mkdir(exist_ok=True)
            output = stack.compose("--profile", "db", "--profile", "tls", "logs", "--no-color", check=False)
            (logs / f"{stack.project}.log").write_text(output.stdout)
        stack.compose("--profile", "db", "--profile", "tls", "down", "-v", "--remove-orphans", check=False)


@pytest.fixture(scope="module", autouse=True)
def image():
    sh("docker", "build", "-q", "-t", IMAGE, str(REPO))


def test_image_contains_no_secrets_and_runs_without_root():
    listing = sh("docker", "run", "--rm", IMAGE, "sh", "-c",
                 "id -u; find /app /data -name '.env*' -o -name '*.log' -o -name '*.dump'; "
                 "find /data /app -type f \\( -name '*.png' -o -name '*.jpg' \\); ls /app").stdout.split()
    assert listing == ["10001", "LICENSE", "source"]


def test_missing_secret_is_named(stacks):
    stack = stacks()
    del stack.settings["JWT_SECRET"]
    stack.write()
    result = stack.compose("up", "-d", check=False)
    assert result.returncode != 0 and "JWT_SECRET" in result.stderr


def test_first_start_persistence_backup_and_restore(stacks):
    old = stacks()
    old.up()
    assert requests.get(f"{old.url}/status", timeout=10).status_code == 200
    old.add_zoo()
    published = old.publish()
    assert published.status_code == 200, published.text

    old.compose("down")
    old.up()
    assert old.sql("SELECT slug FROM zoo.zoos") == "testzoo"
    assert old.download().status_code == 200

    old.compose("exec", "-T", "app", "sh", "-c",
                "mkdir -p /data/media/species && echo bild > /data/media/species/tier.png")
    assert "Kein OPENAI_API_KEY_1" in old.compose("logs", "scheduler").stdout
    # Der erste Start hat gesichert; nach dem Neustart ist noch keine neue Sicherung fällig.
    initial = old.compose("exec", "-T", "scheduler", "sh", "-c", "ls /data/backup").stdout.split()
    assert len(initial) == 1, initial
    old.compose("exec", "-T", "scheduler", "python", "tools/backup.py")
    name = old.compose("exec", "-T", "scheduler", "sh", "-c", "ls /data/backup | tail -1").stdout.strip()

    new = stacks()
    new.up()
    new.compose("stop", "app", "scheduler")
    copy = old.env_file.parent / "backup-copy"
    old.compose("cp", "scheduler:/data/backup", str(copy))
    new.compose("cp", str(copy / name), "scheduler:/data/backup/")
    new.compose("run", "--rm", "scheduler", "python", "tools/restore.py", name)
    new.up()
    assert new.sql("SELECT slug FROM zoo.zoos") == "testzoo"
    # Benutzer stammen aus der Sicherung: Anmeldung mit dem alten Passwort.
    new.settings["ADMIN_PASSWORD"] = old.settings["ADMIN_PASSWORD"]
    assert new.login()
    assert new.download().status_code == 200
    assert new.compose("exec", "-T", "app", "cat", "/data/media/species/tier.png").stdout == "bild\n"


def test_export_longer_than_sixty_seconds_completes(stacks, tmp_path):
    wrapper = tmp_path / "slow_export.py"
    wrapper.write_text("import runpy, time\ntime.sleep(75)\n"
                       "runpy.run_path('/app/source/tools/_export_original.py', run_name='__main__')\n")
    original = tmp_path / "original_export.py"
    shutil.copy(REPO / "source" / "tools" / "export_sqlite.py", original)
    override = tmp_path / "slow.yaml"
    override.write_text(
        "services:\n  app:\n    volumes:\n"
        f"      - {wrapper}:/app/source/tools/export_sqlite.py:ro\n"
        f"      - {original}:/app/source/tools/_export_original.py:ro\n")
    stack = stacks(overrides=(override,))
    stack.up()
    # Colima reicht nur das Home-Verzeichnis durch; ohne das fehlt der Ersatz im Container.
    mounted = stack.compose("exec", "-T", "app", "cat", "tools/export_sqlite.py").stdout
    if "time.sleep(75)" not in mounted:
        pytest.skip("Testdateien sind für Docker nicht einbindbar (--basetemp ins Home legen)")
    stack.add_zoo()
    started = time.monotonic()
    published = stack.publish(timeout=200)
    assert published.status_code == 200, published.text
    assert time.monotonic() - started > 75


def test_external_database_servers(stacks, tmp_path):
    network = f"{PREFIX}ext{uuid.uuid4().hex[:8]}"
    password = uuid.uuid4().hex
    servers = {name: f"{network}-{name}" for name in ("zoo", "auth")}
    override = tmp_path / "network.yaml"
    override.write_text(f"networks:\n  default:\n    name: {network}\n    external: true\n")
    sh("docker", "network", "create", network)
    try:
        for name, container in servers.items():
            sh("docker", "run", "-d", "--name", container, "--network", network,
               "-e", f"POSTGRES_PASSWORD={password}", "-e", "POSTGRES_USER=ozd",
               "-e", f"POSTGRES_DB={name}", "postgres:18")
        for container in servers.values():
            for _ in range(60):
                if sh("docker", "exec", container, "pg_isready", "-h", "127.0.0.1", check=False).returncode == 0:
                    break
                time.sleep(1)
        stack = stacks(overrides=(override,), extra={
            "COMPOSE_PROFILES": "", "PG_HOST": servers["zoo"], "PG_USER": "ozd", "PG_NAME": "zoo",
            "AUTH_HOST": servers["auth"], "AUTH_USER": "ozd", "AUTH_NAME": "auth",
        })
        stack.settings.update(PG_PASSWORD=password, AUTH_PASSWORD=password)
        stack.write()
        stack.up()
        assert stack.login()
        assert "db" not in stack.compose("ps", "--services").stdout.split()

        sh("docker", "stop", servers["auth"])
        assert requests.get(f"{stack.url}/status", timeout=30).status_code == 503
        init = stack.compose("run", "--rm", "-e", "DB_WAIT_SECONDS=3", "init", check=False)
        assert init.returncode != 0
        assert "auth-Datenbank nicht erreichbar" in init.stdout + init.stderr
        stack.compose("down", "-v", "--remove-orphans")
    finally:
        for container in servers.values():
            sh("docker", "rm", "-f", "-v", container, check=False)
        sh("docker", "network", "rm", network, check=False)


def test_https_with_internal_certificate(stacks, tmp_path):
    stack = stacks(scheme="https", setup_args=("--tls", "internal"))
    stack.up()
    root_cert = tmp_path / "root.crt"
    for _ in range(60):
        result = stack.compose("cp", "caddy:/data/caddy/pki/authorities/local/root.crt", str(root_cert), check=False)
        if result.returncode == 0:
            try:
                assert requests.get(f"{stack.url}/status", verify=str(root_cert), timeout=10).status_code == 200
                break
            except requests.exceptions.ConnectionError:
                pass
        time.sleep(1)
    else:
        raise AssertionError(stack.compose("logs", "caddy").stdout)
    assert stack.login(verify=str(root_cert))


def test_config_page_shows_address_and_changes_password(tmp_path):
    stack = Stack(tmp_path / "config")
    try:
        stack.up()
        page = f"http://localhost:{stack.config_port}/"
        response = requests.get(page, timeout=10)
        assert response.status_code == 200 and stack.url in response.text
        assert "data:image/png;base64," in response.text
        assert response.headers["Cache-Control"] == "no-store"
        # Die API bietet die Seite nicht an.
        assert requests.post(f"{stack.url}/password", timeout=10).status_code == 404

        session = requests.post(f"{stack.url}/api/v1/auth/login", timeout=10, json={
            "email": ADMIN, "password": stack.settings["ADMIN_PASSWORD"]}).json()

        def change(current, new, repeat=None):
            return requests.post(page + "password", timeout=10, data={
                "email": ADMIN, "current": current, "new": new, "repeat": repeat or new})

        old, new = stack.settings["ADMIN_PASSWORD"], "ein-neues-passwort-42"
        assert change("falsches-passwort", new).status_code == 403
        assert change(old, "kurz").status_code == 400
        assert change(old, new, "vertippt-vertippt").status_code == 400
        assert change(old, new).status_code == 200

        refresh = requests.post(f"{stack.url}/api/v1/auth/refresh", timeout=10,
                                json={"refresh_token": session["refresh_token"]})
        assert refresh.status_code == 403
        stack.settings["ADMIN_PASSWORD"] = new
        stack.login()
        # Nach fünf Fehlversuchen ist das Konto gesperrt, auch mit richtigem Passwort.
        for _ in range(5):
            assert change("falsches-passwort", "noch-ein-passwort-43").status_code == 403
        assert change(new, "noch-ein-passwort-43").status_code == 403
    finally:
        stack.compose("down", "-v", check=False)
