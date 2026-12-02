# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for GlobalHours (2026-12-01).

The only file the app loads is its own settings.json; a corrupted or
hand-edited file (bad JSON, wrong types, bogus timezone names,
out-of-range work hours) must fall back to safe defaults instead of
crashing later in check_partner()/dst_change_near().
"""
import json
import os
import sys
import unittest
from datetime import date, datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import tzcore
except ImportError as exc:  # e.g. optional deps (holidays) not installed
    raise unittest.SkipTest(f"tzcore unavailable: {exc}")


def _load_with(tmp_path, payload_text):
    p = tmp_path / "settings.json"
    p.write_text(payload_text, encoding="utf-8")
    old = tzcore.settings_path
    tzcore.settings_path = lambda: str(p)
    try:
        return tzcore.load_state()
    finally:
        tzcore.settings_path = old


def test_load_state_missing_and_corrupt_files(tmp_path):
    old = tzcore.settings_path
    tzcore.settings_path = lambda: str(tmp_path / "nope.json")
    try:
        assert tzcore.load_state().own.zone == "Asia/Tokyo"
    finally:
        tzcore.settings_path = old
    st = _load_with(tmp_path, "{not json at all")
    assert st.partners == [] and st.own.zone == "Asia/Tokyo"
    st = _load_with(tmp_path, "")
    assert st.partners == []


def test_load_state_wrong_types_fall_back(tmp_path):
    st = _load_with(tmp_path, '["a", "list"]')
    assert st.own.zone == "Asia/Tokyo"
    st = _load_with(tmp_path, '{"own": 42, "partners": "x"}')
    assert st.partners == []


def test_load_state_bogus_zone_and_hours_are_sanitised(tmp_path):
    payload = {
        "own": {"zone": "Bogus/Zone", "country_code": "JP",
                "work_start": "99:99", "work_end": "18:00"},
        "partners": [
            {"name": "bad", "country_code": "JP", "city": "X",
             "zone": "Bogus/Zone", "work_start": "x", "work_end": "y"},
            {"name": "good", "country_code": "JP", "city": "Tokyo",
             "zone": "Asia/Tokyo", "work_start": "09:00",
             "work_end": "17:00"},
        ],
        "lang": "ja", "theme": "dark",
    }
    st = _load_with(tmp_path, json.dumps(payload))
    assert st.own.zone == "Asia/Tokyo"  # fell back to defaults
    assert [p.name for p in st.partners] == ["good"]  # bad one dropped
    # And the surviving state actually works end to end:
    res = tzcore.check_partner(
        datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc), st.own,
        st.partners[0])
    assert res.offset_label.startswith("UTC")


def test_dst_change_near_valid_zone():
    assert tzcore.dst_change_near("Asia/Tokyo", date(2026, 1, 5)) is None
