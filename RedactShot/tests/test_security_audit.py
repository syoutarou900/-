# -*- coding: utf-8 -*-
"""Security-audit adversarial tests for RedactShot (2026-12-01).

Covers the pure core paths (detect / effects / ocr wrapper): hostile
word lists, out-of-range geometry, huge strings, and the Tesseract
subprocess timeout regression (previously no timeout -> hang risk).
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import detect
import effects
import ocr


def test_detect_empty_and_missing_words():
    assert detect.detect([], 100, 100) == []
    assert detect.detect([{"text": "", "x": 0, "y": 0, "w": 0, "h": 0,
                           "line": 0}], 100, 100) == []


def test_detect_huge_and_unicode_words():
    big = "あ" * 100_000
    words = [{"text": big, "x": 0, "y": 0, "w": 10, "h": 10, "line": 0},
             {"text": "😀🎉 test@example.com", "x": 0, "y": 20, "w": 50,
              "h": 10, "line": 1}]
    out = detect.detect(words, 100, 100)
    assert isinstance(out, list)


def test_detect_negative_and_overflow_geometry():
    words = [{"text": "test@example.com", "x": -10**9, "y": -10**9,
              "w": 10**12, "h": 10**12, "line": 0}]
    out = detect.detect(words, 100, 100)
    for c in out:  # every candidate box must be clipped into the image
        assert 0 <= c.x and 0 <= c.y and c.x + c.w <= 100 and c.y + c.h <= 100


def test_effects_out_of_range_regions_do_not_crash():
    from PIL import Image
    img = Image.new("RGB", (20, 20), (255, 255, 255))
    items = [(-10**6, -10**6, 10**7, 10**7), (5, 5, 0, 0),
             (19, 19, 500, 500)]
    out = effects.apply_effects(img, [(x, y, w, h, "blur", 5)
                                      for (x, y, w, h) in items])
    assert out.size == (20, 20)


def test_ocr_missing_tesseract_raises_unavailable(monkeypatch=None):
    old = ocr._find_tesseract
    ocr._find_tesseract = lambda: None
    try:
        try:
            ocr.run_ocr("whatever.png", "ja")
        except ocr.OcrUnavailable:
            pass
        else:
            raise AssertionError("missing tesseract must raise OcrUnavailable")
    finally:
        ocr._find_tesseract = old


def test_ocr_timeout_becomes_unavailable_not_hang():
    old_find, old_run = ocr._find_tesseract, ocr.subprocess.run
    ocr._find_tesseract = lambda: "/bin/true"

    def fake_run(cmd, **kwargs):
        assert kwargs.get("timeout"), "subprocess.run must pass a timeout"
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    ocr.subprocess.run = fake_run
    try:
        try:
            ocr.run_ocr("x.png", "ja")
        except ocr.OcrUnavailable:
            pass
        else:
            raise AssertionError("timeout must raise OcrUnavailable")
    finally:
        ocr._find_tesseract, ocr.subprocess.run = old_find, old_run
