# -*- coding: utf-8 -*-
"""Security hardening / adversarial tests for TashikaMail.

Added by the 2026-12-01 security audit follow-up (Group A).  Covers the
two audit fixes (attachment-name sanitising in parse_eml, traversal in
export_renamed_copies) plus hostile inputs: empty / truncated / corrupt
files and hostile attachment names must never write outside the target
directory and must not leak exceptions to the caller.
"""
import os
import sys
import tempfile
import unittest
from email.message import EmailMessage

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import core
import core_checks as cc


def make_eml(path, attachment_name, payload=b"hello"):
    msg = EmailMessage()
    msg["From"] = "me@mycompany.example"
    msg["To"] = "taro@alphacorp.co.jp"
    msg["Subject"] = "Test"
    msg.set_content("body text")
    msg.add_attachment(payload, maintype="application",
                       subtype="octet-stream", filename=attachment_name)
    with open(path, "wb") as fh:
        fh.write(bytes(msg))


class TestSafeAttachmentName(unittest.TestCase):
    def test_dotdot_and_friends_become_fixed_name(self):
        for bad in ("..", ".", "", "/", "\\"):
            self.assertEqual(core.safe_attachment_name(bad), "attachment")

    def test_traversal_reduced_to_basename(self):
        self.assertEqual(core.safe_attachment_name("../../evil.txt"),
                         "evil.txt")
        self.assertEqual(core.safe_attachment_name("..\\..\\evil.txt"),
                         "evil.txt")
        self.assertEqual(core.safe_attachment_name("/abs/path/f.txt"),
                         "f.txt")

    def test_normal_and_emoji_names_pass_through(self):
        self.assertEqual(core.safe_attachment_name("請求書.pdf"), "請求書.pdf")
        self.assertEqual(core.safe_attachment_name("report📄.txt"),
                         "report📄.txt")

    def test_very_long_name_is_capped(self):
        name = core.safe_attachment_name("あ" * 300 + ".txt")
        self.assertLessEqual(len(name.encode("utf-8")), 200)
        self.assertTrue(name.endswith(".txt"))


class TestParseEmlHostileNames(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.out = os.path.join(self.tmp, "parts")
        self.eml = os.path.join(self.tmp, "mail.eml")

    def _parse_one(self, attachment_name):
        make_eml(self.eml, attachment_name)
        return core.parse_eml(self.eml, out_dir=self.out)

    def _assert_inside_out(self, data):
        self.assertEqual(len(data["attachments"]), 1)
        dest = data["attachments"][0]["path"]
        self.assertEqual(os.path.dirname(os.path.abspath(dest)),
                         os.path.abspath(self.out))
        self.assertTrue(os.path.isfile(dest))
        return dest

    def test_dotdot_name(self):
        dest = self._assert_inside_out(self._parse_one(".."))
        self.assertEqual(os.path.basename(dest), "attachment")

    def test_traversal_name(self):
        dest = self._assert_inside_out(self._parse_one("../../evil.txt"))
        self.assertEqual(os.path.basename(dest), "evil.txt")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "evil.txt")))

    def test_windows_traversal_name(self):
        dest = self._assert_inside_out(self._parse_one("..\\..\\win.txt"))
        self.assertEqual(os.path.basename(dest), "win.txt")

    def test_emoji_and_long_names(self):
        self._assert_inside_out(self._parse_one("請求書📄✨.txt"))
        dest = self._assert_inside_out(self._parse_one("a" * 300 + ".bin"))
        self.assertLessEqual(len(os.path.basename(dest).encode("utf-8")),
                             200 + 8)  # + collision suffix headroom


class TestExportRenamedCopiesTraversal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "src.txt")
        with open(self.src, "w", encoding="utf-8") as fh:
            fh.write("data")
        self.att = core.Attachment(path=self.src, name="src.txt")
        self.out = os.path.join(self.tmp, "out")

    def test_traversal_new_name_stays_inside(self):
        written = cc.export_renamed_copies(
            {self.src: "../escaped.txt"}, [self.att], self.out)
        self.assertEqual(len(written), 1)
        self.assertEqual(os.path.dirname(os.path.abspath(written[0])),
                         os.path.abspath(self.out))
        self.assertFalse(os.path.exists(os.path.join(self.tmp,
                                                     "escaped.txt")))

    def test_dotdot_new_name_becomes_fixed(self):
        written = cc.export_renamed_copies(
            {self.src: ".."}, [self.att], self.out)
        self.assertEqual(len(written), 1)
        self.assertEqual(os.path.basename(written[0]), "attachment")

    def test_normal_new_name_unchanged(self):
        written = cc.export_renamed_copies(
            {self.src: "invoice_20260101.txt"}, [self.att], self.out)
        self.assertEqual(os.path.basename(written[0]),
                         "invoice_20260101.txt")


class TestHostileFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def _write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_empty_eml_does_not_raise(self):
        data = core.parse_eml(self._write("empty.eml", b""),
                              keep_attachments=False)
        self.assertIsInstance(data, dict)

    def test_truncated_eml_does_not_raise(self):
        good = os.path.join(self.tmp, "good.eml")
        make_eml(good, "a.txt")
        with open(good, "rb") as fh:
            blob = fh.read()
        data = core.parse_eml(self._write("cut.eml", blob[:40]),
                              keep_attachments=False)
        self.assertIsInstance(data, dict)

    def test_corrupt_pdf_becomes_error_not_exception(self):
        att = core.read_attachment(self._write("fake.pdf",
                                               b"this is not a pdf"))
        self.assertFalse(att.readable)
        self.assertTrue(att.error)

    def test_corrupt_xlsx_becomes_error_not_exception(self):
        att = core.read_attachment(self._write("fake.xlsx",
                                               b"\x00\x01garbage"))
        self.assertFalse(att.readable)
        self.assertTrue(att.error)

    def test_corrupt_docx_becomes_error_not_exception(self):
        att = core.read_attachment(self._write("fake.docx",
                                               b"plain text, not a zip"))
        self.assertFalse(att.readable)
        self.assertTrue(att.error)

    def test_zero_byte_txt(self):
        att = core.read_attachment(self._write("zero.txt", b""))
        self.assertFalse(att.readable)

    def test_huge_number_in_body(self):
        att = core.read_attachment(
            self._write("big.txt",
                        ("金額 999999999999999999999999999999 円").encode()))
        self.assertTrue(att.readable)


if __name__ == "__main__":
    unittest.main()
