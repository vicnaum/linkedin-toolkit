"""Tests for lnx.pipeline.merge.merge_phase."""

import json
from pathlib import Path

import pytest

from lnx.pipeline.merge import merge_phase


def _seed_batch(phase_dir: Path, idx: int, payload):
    batch = phase_dir / f"batch_{idx:03d}"
    batch.mkdir(parents=True, exist_ok=True)
    (batch / "input.json").write_text("[]")
    (batch / "prompt.md").write_text("# stub")
    if payload is not None:
        (batch / "output.json").write_text(json.dumps(payload))


def test_merge_phase_collects_lists(tmp_path: Path):
    phase_dir = tmp_path / "phase2"
    _seed_batch(phase_dir, 0, [{"id": 1}, {"id": 2}])
    _seed_batch(phase_dir, 1, [{"id": 3}])

    merged_path, n = merge_phase(phase=2, output=tmp_path)

    assert merged_path == tmp_path / "phase2_merged.json"
    assert n == 3
    data = json.loads(merged_path.read_text())
    assert sorted(d["id"] for d in data) == [1, 2, 3]


def test_merge_phase_handles_envelope_with_validation_errors(tmp_path: Path):
    """If an agent emits {records: [...], _validation_errors: [...]} we extract records."""
    phase_dir = tmp_path / "phase2"
    _seed_batch(phase_dir, 0, {
        "records": [{"id": "r1"}],
        "_validation_errors": [{"index": 0, "msg": "stub"}],
    })

    merged_path, n = merge_phase(phase=2, output=tmp_path)
    assert n == 1
    data = json.loads(merged_path.read_text())
    assert data == [{"id": "r1"}]


def test_merge_phase_skips_missing_outputs(tmp_path: Path, capsys):
    """Batches without output.json are warned about, not fatal."""
    phase_dir = tmp_path / "phase2"
    _seed_batch(phase_dir, 0, [{"id": 1}])
    _seed_batch(phase_dir, 1, None)  # no output.json

    merged_path, n = merge_phase(phase=2, output=tmp_path)
    assert n == 1
    out = capsys.readouterr().out
    assert "Missing 1 batch outputs" in out
    assert "batch_001" in out


def test_merge_phase_tolerates_invalid_json(tmp_path: Path, capsys):
    phase_dir = tmp_path / "phase2"
    _seed_batch(phase_dir, 0, [{"id": 1}])
    bad = phase_dir / "batch_001"
    bad.mkdir()
    (bad / "output.json").write_text("{not json")

    merged_path, n = merge_phase(phase=2, output=tmp_path)
    assert n == 1
    assert "invalid JSON" in capsys.readouterr().out


def test_merge_phase_raises_when_phase_dir_missing(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        merge_phase(phase=99, output=tmp_path)
