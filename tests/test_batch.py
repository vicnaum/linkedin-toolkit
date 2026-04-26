"""Tests for lnx.pipeline.batch.write_batches."""

import json
from pathlib import Path

from lnx.pipeline.batch import write_batches


def _make_items(n: int) -> list:
    return [{"i": i, "company": f"co_{i}"} for i in range(n)]


def test_write_batches_creates_input_prompt_per_chunk(tmp_path: Path):
    items = _make_items(7)
    prompts = write_batches(
        items=items, phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=3,
    )
    assert len(prompts) == 3  # 3 + 3 + 1
    for i, p in enumerate(prompts):
        assert p.name == "prompt.md"
        assert p.parent.name == f"batch_{i:03d}"
        assert (p.parent / "input.json").exists()
        # output.json doesn't exist yet — agent will create it
        assert not (p.parent / "output.json").exists()


def test_write_batches_substitutes_placeholders(tmp_path: Path):
    items = _make_items(2)
    prompts = write_batches(
        items=items, phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=10,
    )
    text = prompts[0].read_text()
    # Should NOT contain the literal placeholders any more.
    assert "{batch_path}" not in text
    assert "{output_path}" not in text
    assert "{victor_profile}" not in text
    # Should contain absolute paths to the local files.
    assert str(tmp_path) in text


def test_write_batches_cleans_stale_dirs_on_rerun(tmp_path: Path):
    """Re-running phase 2 with a smaller batch list should NOT leave orphan
    batch_NNN/ from a prior larger run — otherwise merge_phase later picks
    up stale outputs and inflates the merged dataset."""
    # First run: 5 batches
    write_batches(
        items=_make_items(25), phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=5,
    )
    phase_dir = tmp_path / "phase2"
    first_batches = sorted(p.name for p in phase_dir.glob("batch_*"))
    assert len(first_batches) == 5

    # Simulate an agent finishing all batches.
    for batch_dir in phase_dir.glob("batch_*"):
        (batch_dir / "output.json").write_text("[]")

    # Re-run with FEWER items → fewer batches.
    write_batches(
        items=_make_items(8), phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=5,
    )
    second_batches = sorted(p.name for p in phase_dir.glob("batch_*"))
    # Should now have only 2 batches (8 / 5 rounded up). Stale 002, 003, 004 gone.
    assert second_batches == ["batch_000", "batch_001"]
    # And no leftover output.json from prior run.
    for batch_dir in phase_dir.glob("batch_*"):
        assert not (batch_dir / "output.json").exists(), \
            f"stale output.json in {batch_dir} after re-run"


def test_write_batches_empty_items_clears_phase_dir(tmp_path: Path):
    """If a re-run produces zero items (everything triaged away), the phase
    dir should be deleted so merge_phase doesn't pick up old batches."""
    write_batches(
        items=_make_items(3), phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=10,
    )
    phase_dir = tmp_path / "phase2"
    assert phase_dir.exists()

    written = write_batches(
        items=[], phase=2, template="classify_opportunities",
        output=tmp_path, batch_size=10,
    )
    assert written == []
    assert not phase_dir.exists()
