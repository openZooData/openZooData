"""
Specs: openzoodata/releases — Installation und Aktualisierung aus Release-Dateien,
gegen eine Wegwerf-Registry.

    OZD_TEST_DOCKER=1 pytest tests_deployment/test_update.py
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import requests

from server import free_port
from test_container import CLEAN_ENV, IMAGE, PREFIX, REPO, sh

pytestmark = pytest.mark.skipif(not os.environ.get("OZD_TEST_DOCKER"), reason="OZD_TEST_DOCKER nicht gesetzt")

OLD, NEW, BROKEN = "v0.0.1-beta.1", "v0.0.1-beta.2", "v0.0.1"


@pytest.fixture(scope="module")
def releases(tmp_path_factory):
    """Drei Versionen: zwei lauffähige und eine, die nicht startet."""
    root = tmp_path_factory.mktemp("releases")
    registry, port = f"{PREFIX}registry{uuid.uuid4().hex[:6]}", free_port()
    image = f"localhost:{port}/openzoodata"
    sh("docker", "run", "-d", "--name", registry, "-p", f"127.0.0.1:{port}:5000", "registry:2")
    try:
        sh("docker", "build", "-t", IMAGE, str(REPO))
        broken = root / "broken"
        broken.mkdir()
        (broken / "Dockerfile").write_text(f"FROM {IMAGE}\nUSER root\nRUN rm /app/source/tools/init.py\nUSER ozd\n")
        sh("docker", "build", "-t", f"{image}:{BROKEN}", str(broken))
        for version in (OLD, NEW):
            sh("docker", "tag", IMAGE, f"{image}:{version}")
        for version in (OLD, NEW, BROKEN):
            sh("docker", "push", f"{image}:{version}")
            sh(sys.executable, str(REPO / "scripts" / "release_files.py"),
               version, str(root / version), "--image", image)
        yield root
    finally:
        sh("docker", "rm", "-f", "-v", registry, check=False)
        for version in (OLD, NEW, BROKEN):
            sh("docker", "rmi", f"{image}:{version}", check=False)


class Server:
    def __init__(self, root: Path, releases: Path):
        self.root, self.releases = root, releases
        self.project = f"{PREFIX}{uuid.uuid4().hex[:8]}"
        self.url = f"http://localhost:{(port := free_port())}"
        self.env = {**CLEAN_ENV, "COMPOSE_PROJECT_NAME": self.project,
                    "OZD_RELEASE_URL": releases.as_uri()}
        root.mkdir()
        for source in (releases / OLD).iterdir():
            (root / source.name).write_bytes(source.read_bytes())
        self.run("sh", "setup.sh", "admin@example.test", self.url)
        with (root / ".env").open("a") as env_file:
            env_file.write(f"APP_PORT={port}\nCONFIG_PORT={free_port()}\n")

    def run(self, *args, check=True):
        result = subprocess.run(args, cwd=self.root, env=self.env, capture_output=True,
                                text=True, timeout=900)
        if check and result.returncode != 0:
            raise AssertionError(f"{args}\n{result.stdout}\n{result.stderr}")
        return result

    def up(self):
        self.run("docker", "compose", "up", "-d", "--wait", "--wait-timeout", "240")

    def update(self, version):
        return self.run("sh", "update.sh", version, check=False)

    def sql(self, statement):
        return self.run("docker", "compose", "exec", "-T", "db", "psql", "-U", "postgres",
                        "-d", "ozd_zoo", "-tAc", statement).stdout.strip()

    def image(self):
        container = self.run("docker", "compose", "ps", "-q", "app").stdout.strip()
        return sh("docker", "inspect", "-f", "{{.Config.Image}}", container).stdout.strip()

    def healthy(self):
        return requests.get(f"{self.url}/status", timeout=10).status_code == 200


@pytest.fixture
def server(tmp_path, releases):
    instance = Server(tmp_path / "server", releases)
    try:
        instance.up()
        yield instance
    finally:
        instance.run("docker", "compose", "down", "-v", "--remove-orphans", check=False)


def test_update_keeps_configuration_and_data(server):
    server.sql("INSERT INTO zoo.zoos (slug, name, is_active) VALUES ('testzoo', 'Testzoo', TRUE)")
    env = (server.root / ".env").read_text()
    (server.root / "compose.override.yaml").write_text("services:\n  redis:\n    labels:\n      own: 'yes'\n")

    result = server.update(NEW)

    assert result.returncode == 0, result.stdout + result.stderr
    assert server.image().endswith(NEW)
    assert server.healthy()
    assert server.sql("SELECT slug FROM zoo.zoos") == "testzoo"
    assert (server.root / ".env").read_text() == env
    assert (server.root / "compose.override.yaml").exists()
    backups = list((server.root / "backups").iterdir())
    assert len(backups) == 1 and (backups[0] / "zoo.dump").stat().st_size > 0


def test_refused_updates_change_nothing(server, releases):
    compose = (server.root / "compose.yaml").read_text()

    assert "nicht verfügbar" in server.update("v9.9.9").stderr
    assert "bereits installiert" in server.update(OLD).stderr
    assert "älter" in server.update("v0.0.1-alpha").stderr

    tampered = releases / NEW / "env.example"
    original = tampered.read_bytes()
    try:
        tampered.write_bytes(original + b"\n")
        assert "Prüfsummen" in server.update(NEW).stderr
    finally:
        tampered.write_bytes(original)

    # Ohne Scheduler gibt es keine Sicherung.
    server.run("docker", "compose", "stop", "scheduler")
    assert "Sicherung gescheitert" in server.update(NEW).stderr

    assert (server.root / "compose.yaml").read_text() == compose
    assert server.image().endswith(OLD)
    assert server.healthy()


def test_failed_start_and_way_back(server):
    server.sql("INSERT INTO zoo.zoos (slug, name, is_active) VALUES ('testzoo', 'Testzoo', TRUE)")

    result = server.update(BROKEN)

    assert result.returncode != 0
    assert "startet nicht" in result.stderr
    # Genau die Schritte ausführen, die das Skript nennt.
    steps = [line.strip() for line in result.stderr.splitlines()
             if line.startswith(("  cp ", "  docker "))]
    assert len(steps) == 8, result.stderr
    for step in steps:
        server.run("sh", "-c", step)
    assert server.image().endswith(OLD)
    assert server.healthy()
    assert server.sql("SELECT slug FROM zoo.zoos") == "testzoo"
