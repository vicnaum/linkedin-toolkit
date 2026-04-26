"""Tests for lnx.pipeline.report formatters and helpers."""

from datetime import datetime, timezone

from lnx.pipeline.report import _money, _ms_to_date, _status_badge


def test_money_both_none():
    assert _money(None, None) == "—"


def test_money_only_min():
    assert _money(200000, None) == "$200k"


def test_money_only_max():
    assert _money(None, 300000) == "≤ $300k"


def test_money_equal_min_max():
    assert _money(250000, 250000) == "$250k"


def test_money_range():
    assert _money(200000, 300000) == "$200-300k"


def test_money_handles_zero_min():
    """Edge case: min explicitly 0 isn't None — should still render."""
    out = _money(0, 100000)
    assert out == "$0-100k"


def test_ms_to_date_none():
    assert _ms_to_date(None) == "—"
    assert _ms_to_date(0) == "—"


def test_ms_to_date_known_value():
    # 2026-04-26 00:00:00 UTC = 1777161600000
    ms = int(datetime(2026, 4, 26, tzinfo=timezone.utc).timestamp() * 1000)
    assert _ms_to_date(ms) == "2026-04-26"


def test_status_badge_open_listed():
    assert "OPEN" in _status_badge("open_listed")


def test_status_badge_dead():
    assert "DEAD" in _status_badge("dead")


def test_status_badge_unknown_value():
    assert _status_badge("unknown_status") == "—"
    assert _status_badge(None) == "—"
