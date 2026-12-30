"""Specs: openzoodata/releases — erzeugte Dateien und Ablauf des Workflows."""

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "release_files.py"


def create(target, version):
    return subprocess.run([sys.executable, str(SCRIPT), version, str(target)],
                          capture_output=True, text=True)


def test_release_files_pin_the_version(tmp_path):
    assert create(tmp_path, "v1.2.3-beta.1").returncode == 0
    compose = (tmp_path / "compose.yaml").read_text()
    assert "  image: ghcr.io/openzoodata/openzoodata:v1.2.3-beta.1\n" in compose
    assert "build:" not in compose
    assert "OZD_IMAGE" not in compose
    sums = dict(line.split()[::-1] for line in (tmp_path / "SHA256SUMS").read_text().splitlines())
    assert sorted(sums) == ["compose.yaml", "env.example", "setup.sh", "update.sh"]
    for name, digest in sums.items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("version", ["1.2.3", "v1.2", "v1.2.3 ", "latest"])
def test_invalid_version_is_rejected(tmp_path, version):
    assert create(tmp_path / "out", version).returncode != 0
    assert not (tmp_path / "out").exists()


def test_publishing_requires_successful_tests():
    workflow = (REPO / ".github" / "workflows" / "release.yml").read_text()
    assert "uses: ./.github/workflows/deployment-tests.yml" in workflow
    assert "  publish:\n    needs: test\n" in workflow
    assert "if:" not in workflow.split("  publish:")[1].split("steps:")[0]
    tests = (REPO / ".github" / "workflows" / "deployment-tests.yml").read_text()
    assert "workflow_call:" in tests
