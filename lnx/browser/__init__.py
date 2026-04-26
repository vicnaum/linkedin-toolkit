"""Browser-side helpers for the toolkit.

The .js files in this directory are self-contained snippets meant to be
pasted into a logged-in linkedin.com tab via Chrome MCP `javascript_tool`
(or DevTools console).

Use `lnx browser <cmd>` from the CLI to print the appropriate snippet to
stdout — Claude (or a human) then copies it into the browser.

Files:
    fetch_profile.js    Single-profile fetch (returns normalized dict)
    cache_profiles.js   Long-running batch cacher with periodic state flushes
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

_BROWSER_DIR = Path(__file__).parent


def snippet(name: str) -> str:
    """Return the contents of a browser snippet (without the .js extension)."""
    path = _BROWSER_DIR / f"{name}.js"
    if not path.exists():
        available = sorted(p.stem for p in _BROWSER_DIR.glob("*.js"))
        raise FileNotFoundError(
            f"No browser snippet '{name}'. Available: {', '.join(available)}"
        )
    return path.read_text()


def list_snippets() -> list[str]:
    return sorted(p.stem for p in _BROWSER_DIR.glob("*.js"))
