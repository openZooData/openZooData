#!/usr/bin/env python3
"""
scripts/release_files.py <Version> <Zielordner> [--image <Name>]

Erzeugt die Dateien, die an ein Release angehängt werden. Die compose.yaml
nennt genau dieses Image und baut nichts.
"""

import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

DOCKER = Path(__file__).resolve().parent.parent / "docker"
IMAGE = "ghcr.io/openzoodata/openzoodata"
VERSION = re.compile(r"v\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?")
COPIED = ("setup.sh", "update.sh", "env.example")
SOURCE_IMAGE = "  image: ${OZD_IMAGE:-openzoodata:local}\n  build:\n    context: ..\n"


def compose_file(version: str, image: str) -> str:
    text = (DOCKER / "compose.yaml").read_text()
    if text.count(SOURCE_IMAGE) != 1:
        raise SystemExit("FEHLER: docker/compose.yaml hat nicht den erwarteten image/build-Block")
    header = f"# OpenZooData {version}. Aktualisieren: sh update.sh <Version>\n"
    body = text.replace(SOURCE_IMAGE, f"  image: {image}:{version}\n")
    return header + body.split("\n", 1)[1]


def create(version: str, target: Path, image: str = IMAGE) -> None:
    if not VERSION.fullmatch(version):
        raise SystemExit(f"FEHLER: {version} ist keine Version der Form vX.Y.Z[-zusatz]")
    target.mkdir(parents=True, exist_ok=True)
    (target / "compose.yaml").write_text(compose_file(version, image))
    for name in COPIED:
        shutil.copy(DOCKER / name, target / name)
    sums = [f"{hashlib.sha256((target / name).read_bytes()).hexdigest()}  {name}\n"
            for name in ("compose.yaml", *COPIED)]
    (target / "SHA256SUMS").write_text("".join(sums))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version")
    parser.add_argument("target", type=Path)
    parser.add_argument("--image", default=IMAGE)
    args = parser.parse_args()
    create(args.version, args.target, args.image)
    return 0


if __name__ == "__main__":
    sys.exit(main())
