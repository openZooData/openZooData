#!/usr/bin/env python3
"""
API-Tests (tests/) gegen eine frische Container-Installation mit künstlichem
Testzoo. Aufruf über scripts/test.sh api. Zusätzliche Argumente gehen an pytest.

Die Installation, ihre Volumes und die Arbeitsdateien werden immer entfernt.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server import free_port  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
HERE = REPO / "tests_deployment"
ADMIN = "admin@example.test"
CLEAN_ENV = {k: os.environ[k] for k in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG") if k in os.environ}
MEDIA = ("species/testloewe.png", "zoo/testzoo/zoo/icon.png")


def run(*args, **kwargs):
    result = subprocess.run(args, env=CLEAN_ENV, capture_output=True, text=True, check=False, **kwargs)
    if result.returncode != 0:
        raise SystemExit(f"FEHLER bei {' '.join(args)}\n{result.stdout}\n{result.stderr}")
    return result.stdout


def skipped_tests(report: Path) -> list[str]:
    found = []
    for case in ET.parse(report).getroot().iter("testcase"):
        if case.find("skipped") is not None:
            module = case.get("classname", "").split(".")[-1]
            found.append(f"{module}.py::{case.get('name')}")
    return found


def allowed_skips() -> set[str]:
    lines = (HERE / "allowed_skips.txt").read_text().splitlines()
    return {line.split()[0] for line in lines if line.strip() and not line.startswith("#")}


def main(pytest_args: list[str]) -> int:
    # Auch beim Beenden von außen soll aufgeräumt werden.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(130))
    project = os.environ.get("OZD_TEST_PREFIX", "ozdtest") + "api" + uuid.uuid4().hex[:6]
    work = Path(tempfile.mkdtemp(prefix="ozd-api-"))
    port = free_port()
    url = f"http://localhost:{port}"
    shutil.copy(REPO / "docker" / "setup.sh", work)
    run(str(work / "setup.sh"), ADMIN, url)
    env_file = work / ".env"
    with env_file.open("a") as handle:
        handle.write(f"APP_PORT={port}\nCONFIG_PORT={free_port()}\nOZD_IMAGE=openzoodata:test\n")
    settings = dict(line.split("=", 1) for line in env_file.read_text().splitlines())
    compose = ("docker", "compose", "-p", project, "-f", str(REPO / "docker" / "compose.yaml"),
               "--env-file", str(env_file))
    try:
        print("Starte Wegwerf-Installation ...", flush=True)
        run(*compose, "up", "-d", "--build", "--wait", "--wait-timeout", "300")
        run(*compose, "exec", "-T", "db", "psql", "-U", "postgres", "-d", "ozd_zoo",
            "-q", "-v", "ON_ERROR_STOP=1", input=(HERE / "testzoo" / "testzoo.sql").read_text())
        run(*compose, "exec", "-T", "app", "python", "-c",
            "import os\nfrom PIL import Image\n"
            f"for name in {json.dumps(MEDIA)}:\n"
            "    path = os.path.join(os.environ['STORAGE_DIR'], name)\n"
            "    os.makedirs(os.path.dirname(path), exist_ok=True)\n"
            "    Image.new('RGB', (64, 64), (40, 120, 80)).save(path)\n")

        login = requests.post(f"{url}/api/v1/auth/login", timeout=20,
                              json={"email": ADMIN, "password": settings["ADMIN_PASSWORD"]})
        login.raise_for_status()
        published = requests.post(f"{url}/api/v1/zoos/testzoo/publish", timeout=120,
                                  headers={"Authorization": f"Bearer {login.json()['access_token']}"})
        published.raise_for_status()
        app = requests.post(f"{url}/api/v1/auth/app_register", json={"device_id": str(uuid.uuid4())}, timeout=20)
        app.raise_for_status()

        # Kopie ohne .env_test: nur die hier erzeugten Zugangsdaten gelten.
        shutil.copytree(REPO / "tests", work / "tests", ignore=shutil.ignore_patterns(".env*", "__pycache__"))
        shutil.copy(REPO / "pytest.ini", work)
        environment = {
            "PATH": os.environ["PATH"], "HOME": str(work),
            "BASE_URL": url, "TEST_EMAIL": ADMIN, "TEST_PASSWORD": settings["ADMIN_PASSWORD"],
            "TEST_APP_TOKEN": app.json()["app_token"], "TEST_ZOO": "testzoo", "TEST_FEED_ZOO": "testzoo",
            "HEALTH_CHECK_KEY": settings["HEALTH_CHECK_KEY"], "JWT_SECRET": settings["JWT_SECRET"],
            "TEST_FOREIGN_ZOO": "nachbarzoo", "TEST_SPECIES_ID": "1", "TEST_ENCLOSURE_SPECIES_ID": "1", "TEST_ENRICHMENT_TEXT_ID": "1",
        }
        report = work / "report.xml"
        print("Starte API-Tests (wegen der Rate-Limits mehrere Minuten) ...", flush=True)
        status = subprocess.run(
            [sys.executable, "-m", "pytest", ".", "-q", "-rfEs", "-p", "no:cacheprovider",
             "-c", "../pytest.ini", "--rootdir=.", "--base-url", url, f"--junitxml={report}", *pytest_args],
            cwd=work / "tests", env=environment, check=False,
        ).returncode

        unexpected = sorted(set(skipped_tests(report)) - allowed_skips()) if report.is_file() else []
        if unexpected:
            print("\nFEHLER: Übersprungen ohne Eintrag in tests_deployment/allowed_skips.txt:")
            for name in unexpected:
                print(f"  {name}")
            status = status or 1
        if status:
            logs = REPO / "test-logs"
            logs.mkdir(exist_ok=True)
            (logs / "api-containers.log").write_text(run(*compose, "logs", "--no-color"))
            print(f"Container-Protokolle: {logs / 'api-containers.log'}")
        return status
    finally:
        subprocess.run([*compose, "down", "-v", "--remove-orphans"], env=CLEAN_ENV,
                       capture_output=True, check=False)
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
