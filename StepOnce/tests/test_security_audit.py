# -*- coding: utf-8 -*-
"""Security audit (2026-12-01): adversarial inputs for StepOnce.

Empty / corrupt / truncated files, wrong extensions, emoji and very long
file names, huge values, and path-traversal payloads in project.json and
in ZIP archives must never crash with a raw traceback type, hang, or
write outside the chosen folder. GUI-free (core only), unittest style
to match test_tejun.py.
"""
import json
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image  # noqa: E402

import core  # noqa: E402
from core import Project, Step  # noqa: E402


class TestProjectLoadAdversarial(unittest.TestCase):
    def _folder_with(self, tmp, payload_bytes):
        folder = os.path.join(tmp, "proj")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "project.json"), "wb") as fh:
            fh.write(payload_bytes)
        return folder

    def test_empty_project_file_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self._folder_with(tmp, b"")
            with self.assertRaises(ValueError):
                Project.load(folder)

    def test_corrupt_project_file_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self._folder_with(tmp, b"{not json at all")
            with self.assertRaises(ValueError):
                Project.load(folder)

    def test_steps_not_a_list_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self._folder_with(tmp, b'{"steps": "nope"}')
            with self.assertRaises(ValueError):
                Project.load(folder)

    def test_malformed_step_entries_do_not_crash(self):
        payload = json.dumps({"title": "x", "steps": [
            {"image_file": "a.png", "mosaics": [{"x": 0}]},
            {"image_file": "b.png", "click": ["a", "b"]},
            {"image_file": "c.png", "mosaics": [{"x": "huge", "y": 0, "w": 0, "h": 0}]},
        ]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            proj = Project.load(self._folder_with(tmp, payload))
            self.assertEqual(len(proj.steps), 3)
            self.assertEqual(proj.steps[0].mosaics, [])   # bad rect dropped
            self.assertIsNone(proj.steps[1].click)        # bad click dropped

    def test_image_file_traversal_is_sanitized_on_load_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Project(title="t")
            proj.add_step(Step(image_file="../../evil.png"),
                          Image.new("RGB", (4, 4)))
            dest = os.path.join(tmp, "out")
            proj.save(dest)
            self.assertFalse(os.path.exists(os.path.join(tmp, "evil.png")))
            self.assertTrue(os.path.exists(
                os.path.join(dest, "images", "evil.png")))
            loaded = Project.load(dest)
            self.assertEqual(loaded.steps[0].image_file, "evil.png")

    def test_emoji_and_long_file_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "😀プロジェクト" + "あ" * 50)
            proj = Project(title="絵文字🎉")
            proj.add_step(Step(), Image.new("RGB", (4, 4)))
            proj.save(folder)
            self.assertEqual(Project.load(folder).title, "絵文字🎉")


class TestImportZipAdversarial(unittest.TestCase):
    def test_traversal_entries_stay_inside_dest(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = os.path.join(tmp, "bad.zip")
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("../../evil.txt", "EVIL")
                zf.writestr("/abs/evil2.txt", "EVIL")
                zf.writestr("images/", "")
                zf.writestr("project.json", '{"title": "z", "steps": []}')
            dest = os.path.join(tmp, "imp")
            Project.import_zip(zpath, dest)
            self.assertFalse(os.path.exists(os.path.join(tmp, "evil.txt")))
            self.assertTrue(os.path.exists(os.path.join(dest, "evil.txt")))

    def test_corrupt_zip_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = os.path.join(tmp, "bad.zip")
            with open(zpath, "wb") as fh:
                fh.write(b"PK\x03\x04corrupt-truncated")
            with self.assertRaises(zipfile.BadZipFile):
                Project.import_zip(zpath, os.path.join(tmp, "imp"))

    def test_zero_byte_zip_is_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = os.path.join(tmp, "empty.zip")
            open(zpath, "wb").close()
            with self.assertRaises(zipfile.BadZipFile):
                Project.import_zip(zpath, os.path.join(tmp, "imp"))


class TestDeepLAdversarial(unittest.TestCase):
    def test_empty_key_not_configured(self):
        self.assertFalse(core.DeepLTranslator("").configured)
        self.assertFalse(core.DeepLTranslator(None).configured)

    def test_empty_text_raises_deepl_error_not_network(self):
        t = core.DeepLTranslator("dummy-key")
        with self.assertRaises(core.DeepLTranslator.DeepLError):
            t.translate("", "en")


if __name__ == "__main__":
    unittest.main()
