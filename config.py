"""Environment configuration with VY branding and backwards compatibility."""
from __future__ import annotations

import os


def get_env(name: str, default: str | None = None) -> str | None:
    """Prefer VY-prefixed settings while continuing to accept existing YS settings."""
    if name.startswith("VY_"):
        value = os.getenv("VY_" + name[3:])
        if value:
            return value
    elif name.startswith("VY_"):
        value = os.getenv(name)
        if value:
            return value
        return os.getenv("VY_" + name[3:], default)
    return os.getenv(name, default)
