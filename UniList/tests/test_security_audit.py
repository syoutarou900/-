# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for UniList (added 2026-12-01).

Feeds empty / corrupt / mislabelled / oddly-named inputs to the main
loading paths and requires: no hang, no unhandled crash type beyond a
clear exception the GUI already catches, and clear ValueErrors from
session loading.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core


def _write(tmp_path, name, data):
    p = tmp_path / name
    if isinstance(data, str):
        data = data.encode("utf-8")
    p.write_bytes(data)
    return str(p)


def test_load_table_empty_csv(tmp_path):
    t = core.load_table(_write(tmp_path, "empty.csv", b""))
    assert t.headers == [] and t.rows == []


def test_load_table_zero_bytes_and_garbage_csv(tmp_path):
    t = core.load_table(_write(tmp_path, "zero.csv", b""))
    assert t.rows == []
    # Invalid-UTF16-looking garbage must decode somehow, never raise.
    t = core.load_table(_write(tmp_path, "bad.csv", b"\xff\xfe\x00bad\x00"))
    assert isinstance(t.headers, list)


def test_load_table_zip_bytes_named_csv(tmp_path):
    t = core.load_table(_write(tmp_path, "wrong.csv", b"PK\x03\x04zipdata"))
    assert isinstance(t.rows, list)


def test_load_table_emoji_filename(tmp_path):
    p = _write(tmp_path, "名寄せ😀テスト.csv", "名前,電話\n太郎,090-0000\n")
    t = core.load_table(p)
    assert t.headers == ["名前", "電話"] and len(t.rows) == 1


def test_load_table_corrupt_xlsx_raises_clear_error(tmp_path):
    p = _write(tmp_path, "broken.xlsx", b"this is not a zip at all")
    try:
        core.load_table(p)
    except Exception as exc:  # GUI catches Exception and shows it
        assert str(exc) != ""
    else:
        raise AssertionError("corrupt xlsx must not load silently")


def test_load_table_huge_numeric_cells(tmp_path):
    big = "9" * 100_000
    p = _write(tmp_path, "big.csv", f"名前,金額\n太郎,{big}\n")
    t = core.load_table(p)
    assert t.rows[0][1] == big


def test_load_session_truncated_json(tmp_path):
    p = _write(tmp_path, "sess.json", '{"headers": ["a"], "rol')
    try:
        core.Engine().load_session(p)
    except ValueError:
        pass
    else:
        raise AssertionError("truncated session must raise ValueError")


def test_load_session_wrong_shape_is_valueerror(tmp_path):
    for payload in ('[1,2,3]', '{"headers": []}', '{"headers": [], '
                    '"roles": [], "next_uid": "x", "original": [], '
                    '"rows": [], "merge_log": []}'):
        p = _write(tmp_path, "sess.json", payload)
        try:
            core.Engine().load_session(p)
        except ValueError:
            pass
        else:
            raise AssertionError(f"bad session shape accepted: {payload}")


def test_load_session_bad_row_entry_is_valueerror(tmp_path):
    payload = {"headers": [], "roles": [], "next_uid": 1, "original": [],
               "rows": [{"uid": 1}], "merge_log": []}
    p = _write(tmp_path, "sess.json", json.dumps(payload))
    try:
        core.Engine().load_session(p)
    except ValueError:
        pass
    else:
        raise AssertionError("row without values must raise ValueError")


def test_session_roundtrip_still_works(tmp_path):
    eng = core.Engine()
    eng.load(core.Table(["名前", "電話"], [["太郎", "090"], ["花子", "080"]]))
    p = str(tmp_path / "ok.json")
    eng.save_session(p)
    eng2 = core.Engine().load_session(p)
    assert eng2.headers == ["名前", "電話"] and len(eng2.rows) == 2
