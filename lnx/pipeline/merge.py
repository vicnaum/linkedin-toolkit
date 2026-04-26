"""Collect per-batch agent outputs into a single dataset for the phase."""

from __future__ import annotations

import json
from pathlib import Path


def merge_phase(*, phase: int, output: Path) -> tuple[Path, int]:
    """Collect all `phase{N}/batch_*/output.json` into `phase{N}_merged.json`.

    Returns (merged_path, count). Raises FileNotFoundError if no batches exist.
    """
    phase_dir = output / f"phase{phase}"
    if not phase_dir.exists():
        raise FileNotFoundError(f"phase {phase} dir does not exist: {phase_dir}")

    merged: list = []
    missing: list[str] = []
    for batch_dir in sorted(phase_dir.glob("batch_*")):
        out_path = batch_dir / "output.json"
        if not out_path.exists():
            missing.append(str(batch_dir.name))
            continue
        try:
            payload = json.loads(out_path.read_text())
        except json.JSONDecodeError as e:
            print(f"  WARN: {batch_dir.name}/output.json is invalid JSON: {e}")
            continue
        if isinstance(payload, list):
            merged.extend(payload)
        elif isinstance(payload, dict) and "_validation_errors" in payload:
            # Tolerate the {records, _validation_errors} envelope shape.
            merged.extend(payload.get("records") or [])
        else:
            print(f"  WARN: {batch_dir.name}/output.json: unexpected shape, skipping")

    if missing:
        print(f"  Missing {len(missing)} batch outputs: {', '.join(missing[:5])}{'...' if len(missing) > 5 else ''}")

    merged_path = output / f"phase{phase}_merged.json"
    merged_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False))
    return merged_path, len(merged)
