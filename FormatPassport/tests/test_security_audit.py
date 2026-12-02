# -*- coding: utf-8 -*-
"""Security audit (2026-12-01): adversarial inputs for FormatPassport.

No network: load_table / parsers only. Bad inputs must raise a clear
ValueError (the GUI shows it) or return an empty table — never hang or
crash with a raw internal error type.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return str(p)


def test_empty_and_zero_byte_csv(tmp_path):
    assert core.load_table(_write(tmp_path, "e.csv", b"")).rows == []


def test_wrong_extension_binary_is_tolerated(tmp_path):
    t = core.load_table(_write(tmp_path, "fake.png", b"\x89PNG\r\n\x1a\nx,y\n1,2\n"))
    assert t.rows is not None


def test_truncated_xlsx_is_clear_error(tmp_path):
    with pytest.raises(ValueError):
        core.load_table(_write(tmp_path, "bad.xlsx", b"PK\x03\x04garbage"))


def test_oversized_csv_field_is_clear_error(tmp_path):
    with pytest.raises(ValueError):
        core.load_table(_write(tmp_path, "big.csv", "a,b\n" + "9" * 300000 + ",x\n"))


def test_huge_number_cell_does_not_crash(tmp_path):
    t = core.load_table(_write(tmp_path, "n.csv", "amt\n" + "9" * 5000 + "\n"))
    assert len(t.rows) == 1


def test_nul_bytes_and_emoji(tmp_path):
    t = core.load_table(_write(tmp_path, "😀ファイル.csv", b"a,b\n1,\x002\n"))
    assert len(t.rows) == 1


def test_very_long_filename(tmp_path):
    t = core.load_table(_write(tmp_path, "x" * 150 + ".csv", "a\n1\n"))
    assert len(t.rows) == 1


def test_fx_parsers_tolerate_garbage():
    assert core.parse_mufg_js("not js at all") is None
    assert core.parse_mufg_js(b"\xff\xfe\x00garbage") is None
