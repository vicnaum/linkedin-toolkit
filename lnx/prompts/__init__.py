"""Prompt template loader.

Templates live in `lnx/prompts/*.md`. Use `{batch_path}`, `{output_path}`,
and `{victor_profile}` placeholders for the per-batch substitutions.
"""

from __future__ import annotations

from pathlib import Path

_PROMPTS_DIR = Path(__file__).parent


def load_template(name: str) -> str:
    """Return the raw text of a prompt template (without the .md extension)."""
    path = _PROMPTS_DIR / f"{name}.md"
    if not path.exists():
        available = sorted(p.stem for p in _PROMPTS_DIR.glob("*.md"))
        raise FileNotFoundError(
            f"No prompt template '{name}'. Available: {', '.join(available)}"
        )
    return path.read_text()


def list_templates() -> list[str]:
    return sorted(p.stem for p in _PROMPTS_DIR.glob("*.md"))
