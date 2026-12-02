# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for TranscribeGuard (2026-12-01).

Main loading path is core.extract_file(); every malformed input must
come back as items/notice or one clear exception, never a hang or a
bare crash, and oversized images must be refused before decoding.
"""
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


def test_extract_empty_txt_and_csv(tmp_path):
    items, notice = core.extract_file(_write(tmp_path, "e.txt", b""))
    assert items == []
    items, notice = core.extract_file(_write(tmp_path, "e.csv", b""))
    assert items == []


def test_extract_garbage_bytes_txt(tmp_path):
    items, _ = core.extract_file(_write(tmp_path, "g.txt", b"\x00\xff\xfe" * 500))
    assert isinstance(items, list)


def test_extract_unsupported_extension_is_valueerror(tmp_path):
    p = _write(tmp_path, "x.exe", b"MZ")
    try:
        core.extract_file(p)
    except ValueError:
        pass
    else:
        raise AssertionError("unsupported extension must raise ValueError")


def test_extract_truncated_png_returns_empty(tmp_path):
    # PNG magic + truncated header: extract_image must swallow it.
    p = _write(tmp_path, "trunc.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)
    items, notice = core.extract_image(p)
    assert items == []


def test_extract_wrong_content_named_png(tmp_path):
    p = _write(tmp_path, "fake.png", b"just some text, not an image")
    items, _ = core.extract_image(p)
    assert items == []


def test_extract_emoji_filename_txt(tmp_path):
    p = _write(tmp_path, "請求書😀メモ.txt", "品目: ノート\n数量: 3\n")
    items, _ = core.extract_file(p)
    assert isinstance(items, list)


def test_extract_corrupt_xlsx_raises_clear_error(tmp_path):
    p = _write(tmp_path, "broken.xlsx", b"not a zip")
    try:
        core.extract_file(p)
    except Exception as exc:
        assert str(exc) != ""
    else:
        raise AssertionError("corrupt xlsx must not load silently")


def test_extract_image_pixel_bomb_refused_before_decode(tmp_path):
    # A valid tiny PNG whose IHDR is patched to claim 20000x20000
    # (400MP) must be refused by the header-size guard, returning no
    # items instead of attempting a giant decode.
    import struct
    import zlib

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
           + chunk(b"IDAT", zlib.compress(b"\x00" * 100))
           + chunk(b"IEND", b""))
    p = _write(tmp_path, "bomb.png", png)
    items, _ = core.extract_image(p)
    assert items == []
