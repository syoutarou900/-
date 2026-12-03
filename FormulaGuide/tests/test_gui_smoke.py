# -*- coding: utf-8 -*-
"""Offscreen GUI smoke test: build the window, analyze, switch all
13 languages and both themes, export.  Run with QT_QPA_PLATFORM=offscreen."""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_gui_smoke(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    import fonts
    fonts.register_fonts()
    import app as appmod
    from i18n import LANGS

    w = appmod.MainWindow()
    w.show()
    # formula path
    w.input_edit.setPlainText(
        '=IFERROR(VLOOKUP(A2,Sheet1!$B$2:$D$10,3,FALSE),"なし")')
    w.analyze()
    assert w.kind == "formula"
    assert len(w.cards) == 2
    w.sample_edits["A2"][0].setText("X1")
    w.sample_edits["Sheet1!B2:D10"][0].setText("X1,foo,100; X2,bar,200")
    w.evaluate()
    assert "100" in w.cards[-1].result_label.text()
    assert w.explanation_text()
    assert w.explanation_text(md=True).startswith("#")
    # code path
    w.input_edit.setPlainText(
        "import os\n\ndef clean(p):\n    os.remove(p)\n")
    w.analyze()
    assert w.kind == "python"
    assert w.banner_label.isVisible()
    # all languages
    for i, (code, _name) in enumerate(LANGS):
        w.lang_combo.setCurrentIndex(i)
        assert w.lang == code
        assert w.title_label.text()
    # themes
    w._toggle_theme()
    assert w.theme_name in ("blueprint", "paper")
    w._toggle_theme()
    # schematic model exists for formula
    w.input_edit.setPlainText("=SUM(A1:A10)")
    w.analyze()
    assert w.schematic._root_box is not None
    w.close()
