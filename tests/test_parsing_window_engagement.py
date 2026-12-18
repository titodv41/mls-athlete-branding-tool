from datetime import datetime, timezone

import pytest

from mlsbrand.config import window_bounds
from mlsbrand.engagement import capture_time_engagement_pct, total_visible_interactions
from mlsbrand.parsing import ParseError, canonical_key, parse_count, parse_id, parse_timestamp


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_window_inclusive_start_exclusive_end():
    w = window_bounds("UTC")
    assert w.end_utc == utc(2026, 8, 1)
    assert w.contains(utc(2026, 3, 1, 0, 0, 0))
    assert w.contains(utc(2026, 7, 31, 23, 59, 59))
    assert not w.contains(utc(2026, 8, 1, 0, 0, 0))
    assert not w.contains(utc(2026, 2, 28, 23, 59, 59))


def test_window_other_timezone_documented():
    w = window_bounds("America/New_York")
    assert w.start_utc == utc(2026, 3, 1, 5)    # EST (UTC-5) on Mar 1
    assert w.end_utc == utc(2026, 8, 1, 4)      # EDT (UTC-4) on Aug 1
    assert "America/New_York" in w.describe()


def test_counts_missing_vs_zero():
    assert parse_count("0") == (0, None)
    assert parse_count("") == (None, "missing_in_source")
    assert parse_count(None) == (None, "missing_in_source")
    assert parse_count("1,234") == (1234, None)
    for bad in ("1.2K", "-3", "12.5", "abc"):
        with pytest.raises(ParseError):
            parse_count(bad)


def test_ids_stay_text_and_reject_scientific_notation():
    assert parse_id("17900000000000001") == "17900000000000001"
    for bad in ("1.79E+16", "17900000000000001.0", 1.79e16):
        with pytest.raises(ParseError):
            parse_id(bad)


def test_timestamps():
    assert parse_timestamp("2026-03-05T18:22:11+0000") == utc(2026, 3, 5, 18, 22, 11)
    assert parse_timestamp("2026-03-05T13:22:11-05:00") == utc(2026, 3, 5, 18, 22, 11)
    with pytest.raises(ParseError):
        parse_timestamp("2026-03-05T18:22:11")          # naive, no tz given
    assert parse_timestamp("2026-03-05T18:22:11", "UTC") == utc(2026, 3, 5, 18, 22, 11)


def test_canonical_key_prefers_shortcode():
    assert canonical_key("x", "1", "https://www.instagram.com/reel/AbC_1-2/") == "instagram:AbC_1-2"
    assert canonical_key("x", "1", None) == "x:1"


def test_engagement_never_imputes():
    assert total_visible_interactions(None, 5) is None
    assert total_visible_interactions(0, 0) == 0
    assert capture_time_engagement_pct(100, 0, 1000) == 10.0
    assert capture_time_engagement_pct(100, None, 1000) is None
    assert capture_time_engagement_pct(100, 5, 0) is None
    assert capture_time_engagement_pct(100, 5, None) is None
