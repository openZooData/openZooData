"""Startet den Server einer Testinstallation und spricht mit ihm."""

import contextlib
import socket
import subprocess
import sys
import time
import uuid

import requests

ADMIN_EMAIL = "admin@example.test"
ADMIN_PASSWORD = "Test-Passwort-" + uuid.uuid4().hex[:8]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Server:
    def __init__(self, url, log):
        self.url, self.log = url, log

    def output(self):
        return self.log.read_text(errors="replace")

    def app_token(self, headers=None):
        response = requests.post(f"{self.url}/api/v1/auth/app_register",
                                 json={"device_id": str(uuid.uuid4())}, headers=headers, timeout=10)
        return response

    def admin_headers(self):
        response = requests.post(f"{self.url}/api/v1/auth/login",
                                 json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=10)
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}


@contextlib.contextmanager
def running(installation, env=None, cwd=None, source=None):
    port = free_port()
    log = installation.root / f"server-{port}.log"
    source = source or installation.source
    with log.open("w") as handle:
        process = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "--chdir", str(source),
             "--workers", "1", "--bind", f"127.0.0.1:{port}", "app:app"],
            env={**installation.env, **(env or {})}, cwd=cwd or installation.root,
            stdout=handle, stderr=subprocess.STDOUT,
        )
    server = Server(f"http://127.0.0.1:{port}", log)
    try:
        for _ in range(100):
            assert process.poll() is None, server.output()
            with contextlib.suppress(requests.ConnectionError):
                requests.get(f"{server.url}/", timeout=2)
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Server nicht erreichbar:\n" + server.output())
        yield server
    finally:
        process.terminate()
        process.wait(timeout=20)


def create_admin(installation, email=ADMIN_EMAIL, password=ADMIN_PASSWORD, check=True):
    return installation.run("tools/create_admin.py", check=check,
                            env={"ADMIN_EMAIL": email, "ADMIN_PASSWORD": password})
