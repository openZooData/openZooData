"""Prüft beim Start, ob alle Pflichtvariablen gesetzt sind."""

import os

DATABASE_VARIABLES = tuple(
    f"{prefix}_{name}"
    for prefix in ("PG", "AUTH")
    for name in ("HOST", "USER", "PASSWORD", "NAME")
)
APP_VARIABLES = DATABASE_VARIABLES + ("JWT_SECRET", "HEALTH_CHECK_KEY", "PUBLIC_BASE_URL")


def require(names=APP_VARIABLES) -> None:
    """Wirft RuntimeError und nennt alle fehlenden Variablen auf einmal."""
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise RuntimeError("Fehlende Umgebungsvariablen: " + ", ".join(missing))
