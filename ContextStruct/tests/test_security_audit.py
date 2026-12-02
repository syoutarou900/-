# -*- coding: utf-8 -*-
"""Security audit (2026-12-01): adversarial inputs for ContextStruct.

No network: downloads are never invoked; zip handling is tested with
local archives only.
"""
import io
import json
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import context_core
import integrations
import vlm_local


def test_load_profile_empty_and_corrupt(tmp_path):
    p = tmp_path / "p.json"
    p.write_bytes(b"")
    with pytest.raises(Exception):
        context_core.load_profile(str(p))
    p.write_bytes(b"[1,2,3]")
    with pytest.raises(ValueError):
        context_core.load_profile(str(p))
    p.write_bytes(b'{"name": 1, "fields": "notalist"}')
    with pytest.raises(ValueError):
        context_core.load_profile(str(p))
    p.write_bytes(b'{"name": "x", "fields": [123]}')
    with pytest.raises(ValueError):
        context_core.load_profile(str(p))


def test_load_profile_valid_still_works(tmp_path):
    p = tmp_path / "p.json"
    p.write_text(json.dumps({"name": "ok", "fields": [
        {"display_name": "a", "target_column": "a", "keywords": "a",
         "field_type": "text", "required": False}]}), encoding="utf-8")
    assert context_core.load_profile(str(p)).name == "ok"


def test_resolve_filename_strips_traversal():
    assert "/" not in integrations.resolve_filename("../../evil_{date}.csv", "p")
    assert not integrations.resolve_filename("/abs/x_{date}.csv", "p").startswith("/")
    assert integrations.resolve_filename("normal_{date}.csv", "p").startswith("normal_")


def test_safe_extract_refuses_zip_slip(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../evil.txt", "EVIL")
        zf.writestr("ok.txt", "OK")
    buf.seek(0)
    dest = tmp_path / "dest"
    dest.mkdir()
    with zipfile.ZipFile(buf) as zf:
        infos = {i.filename: i for i in zf.infolist()}
        with pytest.raises(ValueError):
            vlm_local._safe_extract(zf, infos["../../evil.txt"], str(dest))
        vlm_local._safe_extract(zf, infos["ok.txt"], str(dest))
    assert (dest / "ok.txt").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_call_vlm_unconfigured_returns_none_without_network(tmp_path):
    img = tmp_path / "😀.png"
    img.write_bytes(b"\x89PNG")
    prof = context_core.preset_profiles()[0]
    assert context_core.call_vlm(str(img), prof, {}) is None
    assert context_core.call_vlm(str(img), prof,
                                 {"vlm_endpoint": "", "vlm_model": "m"}) is None


def test_db_ident_validation_rejects_injection():
    with pytest.raises(ValueError):
        integrations.build_insert("t; DROP TABLE x", {"a": "a"}, {"a": "1"})
    with pytest.raises(ValueError):
        integrations.build_insert("t", {"a": "a--"}, {"a": "1"})
    sql, params = integrations.build_insert("t", {"a": "a"}, {"a": "x'); DROP--"})
    assert params == ["x'); DROP--"]  # value is bound, never interpolated
