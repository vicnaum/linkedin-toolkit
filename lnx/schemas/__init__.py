"""JSON schema loader for pipeline output validation."""

from __future__ import annotations

import json
from pathlib import Path

_SCHEMAS_DIR = Path(__file__).parent


def load_schema(name: str) -> dict:
    """Return the parsed JSON schema (without the .schema.json extension)."""
    path = _SCHEMAS_DIR / f"{name}.schema.json"
    if not path.exists():
        available = sorted(p.stem.replace(".schema", "") for p in _SCHEMAS_DIR.glob("*.schema.json"))
        raise FileNotFoundError(
            f"No schema '{name}'. Available: {', '.join(available)}"
        )
    return json.loads(path.read_text())


def list_schemas() -> list[str]:
    return sorted(p.stem.replace(".schema", "") for p in _SCHEMAS_DIR.glob("*.schema.json"))
