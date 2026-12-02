# -*- coding: utf-8 -*-
"""Security audit (2026-12-01): adversarial inputs for MatchDetective.

No network: the Houjin client is exercised with an injected fetcher
(mock) only, per the audit rule against calling the real API.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import core
import houjin


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return str(p)


def test_empty_and_zero_byte_csv(tmp_path):
    assert core.load_table(_write(tmp_path, "e.csv", b"")).rows == []


def test_truncated_xlsx_is_clear_error(tmp_path):
    with pytest.raises(ValueError):
        core.load_table(_write(tmp_path, "bad.xlsx", b"PK\x03\x04garbage"))


def test_oversized_csv_field_is_clear_error(tmp_path):
    with pytest.raises(ValueError):
        core.load_table(_write(tmp_path, "big.csv", "a,b\n" + "9" * 300000 + ",x\n"))


def test_huge_number_and_emoji_filename(tmp_path):
    t = core.load_table(_write(tmp_path, "😀" * 20 + ".csv", "amt\n" + "9" * 5000 + "\n"))
    assert len(t.rows) == 1


def test_alias_dictionary_corrupt_file_loads_empty(tmp_path):
    p = _write(tmp_path, "aliases.json", b"{corrupt")
    d = core.AliasDictionary(p)
    assert d.entries == []


def test_houjin_parse_rejects_non_api_xml():
    with pytest.raises(houjin.HoujinError):
        houjin.HoujinClient.parse_response(b"<html>not the api</html>")
    with pytest.raises(houjin.HoujinError):
        houjin.HoujinClient.parse_response(b"")
    with pytest.raises(houjin.HoujinError):
        houjin.HoujinClient.parse_response(b"not xml at all")


def test_houjin_no_id_and_empty_name_never_fetch():
    def boom(url, timeout):
        raise AssertionError("must not fetch")
    c = houjin.HoujinClient("", fetcher=boom)
    with pytest.raises(houjin.HoujinError):
        c.search_by_name("株式会社テスト")
    c2 = houjin.HoujinClient("dummy-id", fetcher=boom)
    with pytest.raises(houjin.HoujinError):
        c2.search_by_name("   ")


def test_houjin_url_encodes_name():
    c = houjin.HoujinClient("dummy-id", fetcher=lambda u, t: b"")
    url = c.build_url("悪意&のある=名前")
    assert "%26" in url and "id=dummy-id" in url
