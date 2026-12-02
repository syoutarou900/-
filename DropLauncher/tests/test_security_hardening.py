# -*- coding: utf-8 -*-
"""Security hardening / adversarial tests for DropLauncher.

Added by the 2026-12-01 security audit follow-up (Group A).  Covers the
three audit fixes (ZIP extraction containment, project-label sanitising,
image numeric validation), the DropZone subtitle fix (axis 4), plus
hostile inputs: corrupt / empty files and hostile setting values must
fail with a clear error or be handled safely, and must never write
outside the output directory.
"""
import os
import sys
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import core


@pytest.fixture()
def settings(tmp_path):
    s = dict(core.DEFAULT_SETTINGS)
    s["output_base"] = str(tmp_path / "out")
    s["project"] = "作業"
    return s


# ---------------- safe_project_name (audit fix 2) ----------------

def test_project_traversal_is_sanitised():
    name = core.safe_project_name({"project": "../../x"})
    assert "/" not in name and "\\" not in name
    assert name not in ("", ".", "..")
    assert not name.startswith(".")


def test_project_dots_and_empty_fall_back():
    assert core.safe_project_name({"project": "..."}) == "作業"
    assert core.safe_project_name({"project": ""}) == "作業"
    assert core.safe_project_name({"project": None}) == "作業"
    assert core.safe_project_name({}) == "作業"


def test_project_normal_names_pass_through():
    assert core.safe_project_name({"project": "作業"}) == "作業"
    assert core.safe_project_name({"project": "2026年度 見積"}) == "2026年度 見積"
    assert core.safe_project_name({"project": "📄📊"}) == "📄📊"


def test_project_very_long_is_capped():
    name = core.safe_project_name({"project": "あ" * 500})
    assert len(name) <= 60


def test_sort_rename_with_traversal_project(settings, tmp_path):
    src = tmp_path / "doc.txt"
    src.write_text("hello", encoding="utf-8")
    settings["project"] = "../../escape"
    core.sort_rename_files([src], settings)
    created = [p for p in (tmp_path / "out").rglob("*.txt") if p.is_file()]
    assert len(created) == 1
    assert str(created[0]).startswith(str(tmp_path / "out"))
    assert "escape" in created[0].name and "/" not in created[0].name
    assert not (tmp_path / "escape").exists()


def test_archive_zip_with_traversal_project(settings, tmp_path):
    src = tmp_path / "a.txt"
    src.write_text("x", encoding="utf-8")
    settings["project"] = "../evil"
    dest = core.archive_zip([src], settings)
    assert dest.parent == Path(settings["output_base"]) / "archive"
    assert "/" not in dest.name and "\\" not in dest.name


def test_pdf_merge_with_traversal_project(settings, tmp_path):
    import fitz
    srcs = []
    for i in range(2):
        p = tmp_path / f"p{i}.pdf"
        doc = fitz.open()
        doc.new_page()
        doc.save(p)
        doc.close()
        srcs.append(p)
    settings["project"] = "../../evil"
    dest = core.pdf_merge(srcs, settings)
    assert dest.parent == Path(settings["output_base"]) / "pdf"
    assert dest.exists()


# ---------------- archive_extract containment (audit fix 1) ----------------

def _make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)


def test_zip_slip_sibling_folder_blocked(settings, tmp_path):
    zp = tmp_path / "atk.zip"
    _make_zip(zp, {
        "ok.txt": "fine",
        "sub/inner.txt": "fine too",
        "../atk_展開_evil/pwn.txt": "pwned",
        "../../outside.txt": "pwned",
    })
    dest = core.archive_extract(zp, settings)
    assert (dest / "ok.txt").read_text() == "fine"
    assert (dest / "sub" / "inner.txt").read_text() == "fine too"
    # Nothing may exist outside the extraction destination.
    all_files = {str(p.relative_to(tmp_path))
                 for p in tmp_path.rglob("*") if p.is_file()}
    assert not any("pwn" in f or "outside" in f for f in all_files), all_files


def test_zip_normal_japanese_name_extracts(settings, tmp_path):
    zp = tmp_path / "normal.zip"
    _make_zip(zp, {"請求書.pdf": "dummy", "📄メモ.txt": "memo"})
    dest = core.archive_extract(zp, settings)
    assert (dest / "請求書.pdf").exists()
    assert (dest / "📄メモ.txt").exists()


# ---------------- convert_image numeric validation (audit fix 3) ----------------

def _big_png(tmp_path):
    from PIL import Image
    src = tmp_path / "big.png"
    Image.new("RGB", (2400, 1200), (200, 50, 50)).save(src)
    return src


def test_convert_image_non_numeric_width(settings, tmp_path):
    settings["image_max_width"] = "abc"
    dest = core.convert_image(_big_png(tmp_path), settings)
    from PIL import Image
    with Image.open(dest) as im:
        assert im.width == 1200  # default applied


def test_convert_image_negative_width_clamped(settings, tmp_path):
    settings["image_max_width"] = -1
    dest = core.convert_image(_big_png(tmp_path), settings)
    from PIL import Image
    with Image.open(dest) as im:
        assert im.width == 100  # clamped to the UI minimum


def test_convert_image_huge_width_clamped(settings, tmp_path):
    settings["image_max_width"] = 10 ** 9
    dest = core.convert_image(_big_png(tmp_path), settings)
    from PIL import Image
    with Image.open(dest) as im:
        assert im.width == 2400  # clamped to 8000, so no resize


def test_convert_image_bad_target_kb(settings, tmp_path):
    settings["image_target_kb"] = "xyz"
    dest = core.convert_image(_big_png(tmp_path), settings)
    assert dest.exists()
    settings["image_target_kb"] = 10 ** 9
    dest = core.convert_image(_big_png(tmp_path), settings)
    assert dest.exists()


# ---------------- hostile files ----------------

def test_convert_image_corrupt_raises_clear_error(settings, tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"")
    with pytest.raises(Exception):
        core.convert_image(bad, settings)
    bad.write_bytes(b"not an image at all")
    with pytest.raises(Exception):
        core.convert_image(bad, settings)


def test_archive_zip_empty_list(settings):
    dest = core.archive_zip([], settings)
    assert dest.exists()
    with zipfile.ZipFile(dest) as z:
        assert z.namelist() == []


def test_pdf_merge_empty_list_is_clear_error(settings):
    # A zero-page PDF cannot be saved; this must surface as an ordinary
    # exception (which the UI reports), never a hang or a stray file.
    with pytest.raises(Exception):
        core.pdf_merge([], settings)


def test_archive_extract_corrupt_zip_raises(settings, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"PK\x03\x04 truncated garbage")
    with pytest.raises(Exception):
        core.archive_extract(bad, settings)


# ---------------- DropZone subtitle (axis 4 leftover) ----------------

def test_dropzone_subtitle_lines_can_grow():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import app as appmod
    zone = appmod.DropZone("📄", "Titel", "Zeile1\nZeile2", "#123456",
                           lambda files: None)
    assert zone.maximumHeight() > 1000  # no fixed cap anymore
    # German subtitle with more lines than the initial Japanese one.
    zone.set_texts("Titel", "Eins\nZwei\nDrei", "Hinweis", "de")
    assert len(zone._sub_lbls) == 3
    assert [lb.text() for lb in zone._sub_lbls] == ["Eins", "Zwei", "Drei"]
    # And shrinking back works too.
    zone.set_texts("題", "一行だけ", "ヒント", "ja")
    assert len(zone._sub_lbls) == 1
    assert zone._sub_lbls[0].text() == "一行だけ"
    assert zone._title_lbl.wordWrap()
    assert all(lb.wordWrap() for lb in zone._sub_lbls)
