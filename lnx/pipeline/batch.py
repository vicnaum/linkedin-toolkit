"""Split inputs into per-agent batches and write per-batch prompt files.

The prompt templates in `lnx/prompts/*.md` use `{batch_path}`, `{output_path}`,
and `{victor_profile}` placeholders. This module does the substitution and
writes one prompt + one batch file per chunk, ready for sub-agent dispatch.

Convention:
    {output}/phase{N}/batch_{idx:03d}/input.json     — the batch
    {output}/phase{N}/batch_{idx:03d}/prompt.md      — the agent brief
    {output}/phase{N}/batch_{idx:03d}/output.json    — populated by the agent
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Iterable

from lnx.prompts import load_template


def _chunk(items: list, size: int) -> Iterable[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def write_batches(
    *,
    items: list,
    phase: int,
    template: str,
    output: Path,
    batch_size: int = 50,
    victor_profile: dict | None = None,
) -> list[Path]:
    """Split `items` into chunks, write one prompt + input file per chunk.

    Returns the list of prompt files written (one per batch).
    The agent populates `output.json` next to each prompt.

    Stale batches from a prior larger run of the same phase are removed
    before writing — otherwise `merge_phase` would later glob orphaned
    `batch_NNN/output.json` files and inflate the merged dataset.
    """
    if not items:
        # Empty input still cleans the phase dir so a prior populated run
        # can't poison the next merge.
        phase_dir = output / f"phase{phase}"
        if phase_dir.exists():
            shutil.rmtree(phase_dir)
        return []

    template_text = load_template(template)
    profile_blob = json.dumps(victor_profile or {}, indent=2, ensure_ascii=False)

    phase_dir = output / f"phase{phase}"
    if phase_dir.exists():
        shutil.rmtree(phase_dir)
    phase_dir.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for idx, chunk in enumerate(_chunk(items, batch_size)):
        batch_dir = phase_dir / f"batch_{idx:03d}"
        batch_dir.mkdir(parents=True, exist_ok=True)
        input_path = batch_dir / "input.json"
        output_path = batch_dir / "output.json"
        prompt_path = batch_dir / "prompt.md"

        input_path.write_text(json.dumps(chunk, indent=2, ensure_ascii=False))
        prompt_text = (
            template_text
            .replace("{batch_path}", str(input_path))
            .replace("{output_path}", str(output_path))
            .replace("{victor_profile}", profile_blob)
        )
        prompt_path.write_text(prompt_text)
        written.append(prompt_path)

    return written
