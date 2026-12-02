# -*- coding: utf-8 -*-
"""Security hardening / adversarial tests for PurePaste.

Added by the 2026-12-01 security audit follow-up (Group A).  Covers the
audit fix (a settings file whose JSON is not an object must not crash
startup) plus hostile inputs to the cleaning logic.
"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import app as appmod
from cleaner import DEFAULT_SETTINGS, clean_text


def _load_with_content(monkeypatch, tmp_path, content):
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(appmod, "settings_path", lambda: str(path))
    return appmod.load_settings()


def test_settings_json_array_does_not_crash(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path, "[1, 2, 3]")
    assert s == dict(DEFAULT_SETTINGS, language="ja")


def test_settings_json_string_does_not_crash(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path, '"just a string"')
    assert s == dict(DEFAULT_SETTINGS, language="ja")


def test_settings_json_number_does_not_crash(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path, "42")
    assert s == dict(DEFAULT_SETTINGS, language="ja")


def test_settings_json_null_does_not_crash(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path, "null")
    assert s == dict(DEFAULT_SETTINGS, language="ja")


def test_settings_corrupt_text_does_not_crash(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path, "{not json at all")
    assert s == dict(DEFAULT_SETTINGS, language="ja")


def test_settings_valid_partial_still_merges(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path,
                           json.dumps({"language": "en"}))
    assert s["language"] == "en"
    for key in DEFAULT_SETTINGS:
        assert key in s


def test_settings_unknown_language_falls_back(monkeypatch, tmp_path):
    s = _load_with_content(monkeypatch, tmp_path,
                           json.dumps({"language": "xx"}))
    assert s["language"] == "ja"


# ---------------- clean_text hostile inputs ----------------

def test_clean_empty_and_none():
    assert clean_text("") == ""
    assert clean_text(None) == ""


def test_clean_emoji_only():
    out = clean_text("📄✨🎉")
    assert isinstance(out, str)


def test_clean_environment_dependent_chars():
    # Full-width / compatibility characters are normalised, not crashed on.
    out = clean_text("Ｔｅｓｔ１２３")
    assert out == "Test123"


def test_clean_million_chars():
    out = clean_text("あ" * 1_000_000)
    assert isinstance(out, str)
    assert len(out) <= 1_000_000


def test_clean_newlines_only():
    assert clean_text("\n\n\n").strip() == ""


def test_clean_with_empty_settings():
    assert clean_text("Ｔｅｓｔ", {}) == "Test"
    assert clean_text("Ｔｅｓｔ", None) == "Test"
