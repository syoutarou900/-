# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for VersionDetective (2026-12-01).

analyzer.extract() promises "never raises": every malformed input
must return a FileInfo with status/ reason set.  Also covers the
zip-bomb (decompression) guard and XXE non-expansion.
"""
import os
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import analyzer
import mover


def _write(tmp_path, name, data):
    p = tmp_path / name
    if isinstance(data, str):
        data = data.encode("utf-8")
    p.write_bytes(data)
    return str(p)


def _docx(tmp_path, name, document_xml):
    p = str(tmp_path / name)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", document_xml)
        zf.writestr("docProps/core.xml", "<cp:coreProperties/>")
    return p


def test_extract_empty_and_zero_files(tmp_path):
    # Empty text/csv are legitimately empty documents (status ok with
    # no content); empty office/pdf files are corrupt and must say so.
    for name in ("e.docx", "e.pdf"):
        info = analyzer.extract(_write(tmp_path, name, b""))
        assert info.status in ("error", "hash_only"), (name, info.status)
    for name in ("e.txt", "e.csv"):
        info = analyzer.extract(_write(tmp_path, name, b""))
        assert info.status in ("ok", "error", "hash_only"), (name, info.status)
        assert info.lines == [] and info.cells == {}


def test_extract_truncated_zip(tmp_path):
    info = analyzer.extract(_write(tmp_path, "t.docx", b"PK\x03\x04garbage"))
    assert info.status == "error" and info.error_reason == "corrupt"


def test_extract_wrong_content_for_extension(tmp_path):
    info = analyzer.extract(_write(tmp_path, "w.docx", b"hello plain text"))
    assert info.status == "error"
    info = analyzer.extract(_write(tmp_path, "w.txt", b"PK\x03\x04zipbytes"))
    assert info.status in ("ok", "hash_only", "error")


def test_extract_nonexistent_and_directory(tmp_path):
    info = analyzer.extract(str(tmp_path / "nope.txt"))
    assert info.status == "error" and info.error_reason == "unreadable"
    info = analyzer.extract(str(tmp_path))
    assert info.status == "error"


def test_extract_emoji_and_long_names(tmp_path):
    p = _write(tmp_path, "報告書😀ver2.txt", "line one\nline two\n")
    info = analyzer.extract(p)
    assert info.status == "ok" and len(info.lines) == 2
    long_name = "a" * 200 + ".txt"
    p = _write(tmp_path, long_name, "x\n")
    assert analyzer.extract(p).status == "ok"


def test_extract_zip_bomb_is_refused_by_size_guard(tmp_path, monkeypatch=None):
    # Shrink the caps so the test stays fast; the production caps are
    # 100MB/member and 200MB total (see analyzer module constants).
    old_member, old_total = analyzer.MAX_MEMBER_BYTES, analyzer.MAX_UNCOMPRESSED_BYTES
    analyzer.MAX_MEMBER_BYTES = 1_000_000
    analyzer.MAX_UNCOMPRESSED_BYTES = 2_000_000
    try:
        p = _docx(tmp_path, "bomb.docx",
                  "<w:document>" + "A" * 3_000_000 + "</w:document>")
        info = analyzer.extract(p)
    finally:
        analyzer.MAX_MEMBER_BYTES, analyzer.MAX_UNCOMPRESSED_BYTES = old_member, old_total
    assert info.status == "hash_only" and info.error_reason == "too_large"


def test_extract_xxe_entity_is_not_expanded(tmp_path):
    xml = ('<?xml version="1.0"?>'
           '<!DOCTYPE w:document [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/'
           'wordprocessingml/2006/main"><w:body><w:p><w:r>'
           "<w:t>&xxe;</w:t></w:r></w:p></w:body></w:document>")
    info = analyzer.extract(_docx(tmp_path, "xxe.docx", xml))
    joined = "\n".join(info.lines)
    assert "root:" not in joined  # /etc/passwd content must never appear


def test_mover_unique_destination_never_overwrites(tmp_path):
    d = str(tmp_path)
    (tmp_path / "a.txt").write_text("old", encoding="utf-8")
    dst = mover.unique_destination(d, "a.txt")
    assert os.path.basename(dst) == "a (2).txt"
    assert not os.path.exists(dst)


def test_mover_execute_and_undo_roundtrip(tmp_path, monkeypatch=None):
    # Redirect the move log into the temp dir.
    log_file = str(tmp_path / "move_log.json")
    old = mover.log_path
    mover.log_path = lambda: log_file
    try:
        src = tmp_path / "src.txt"
        src.write_text("data", encoding="utf-8")
        dest_dir = tmp_path / "archive"
        done, errors = mover.execute_moves([(str(src), str(dest_dir))])
        assert not errors and len(done) == 1
        assert (dest_dir / "src.txt").exists() and not src.exists()
        done2, errors2 = mover.undo_last_batch()
        assert not errors2 and len(done2) == 1
        assert src.exists()
    finally:
        mover.log_path = old
