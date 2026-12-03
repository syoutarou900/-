# -*- coding: utf-8 -*-
"""FormulaGuide -- read formulas and code like a blueprint.

Paste an Excel formula, VBA or Python code; the app explains it in
plain words with a drafting-style "anatomy map", step cards in
calculation order, sample-value simulation and danger flags.
Everything is computed locally and deterministically; the app makes
no network calls at all, and the original input is never modified.
"""

from __future__ import annotations

import json
import os
import sys

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QColor, QFont, QGuiApplication, QIcon, QPainter, QPen, QTextCursor,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGraphicsDropShadowEffect,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QPlainTextEdit, QPushButton, QScrollArea,
    QSplitter, QVBoxLayout, QWidget,
)

import appinfo
import codeexplain
import fonts
import fxengine
import fxeval
import fxexplain
import icons
from i18n import LANGS, RTL_LANGS, tr
from schematic import SchematicWidget
from theme import THEMES, qss

SETTINGS_NAME = "settings.json"


def _settings_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    folder = os.path.join(base, appinfo.APP_ID)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, SETTINGS_NAME)


def load_settings():
    try:
        with open(_settings_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(data):
    try:
        with open(_settings_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def parse_grid(text):
    """Parse a sample grid: rows split by newline or ';', cells by ',' or tab."""
    rows = []
    raw_rows = text.replace("\r", "").split("\n") if "\n" in text else text.split(";")
    for r in raw_rows:
        if r.strip() == "":
            continue
        cells = r.split("\t") if "\t" in r else r.split(",")
        rows.append([fxeval.parse_sample(c) for c in cells])
    if len(rows) == 1:
        return rows[0] if len(rows[0]) != 1 else rows[0][0]
    return rows


class FlowSegment(QWidget):
    """One segment of the steps' vertical flow rail: a fine drafted
    line with a node dot aligned to its card's header and a drawn
    chevron at the bottom pointing into the next step.  Everything is
    QPainter line work -- never a font glyph -- so the arrows stay
    crisp at any size and match the blueprint aesthetic."""

    def __init__(self, palette):
        super().__init__()
        self.setFixedWidth(26)
        self._pal = palette
        self._last = False

    def set_palette(self, palette):
        self._pal = palette
        self.update()

    def set_last(self, last):
        self._last = last
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2.0
        line = QColor(self._pal["line"])
        accent = QColor(self._pal["accent"])
        pen = QPen(line, 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawLine(QPointF(cx, 0), QPointF(cx, self.height()))
        # node dot, aligned with the card header (chip row centre)
        ring = QPen(accent, 1.6)
        p.setPen(ring)
        p.setBrush(QColor(self._pal["panel"]))
        p.drawEllipse(QPointF(cx, 23), 5.2, 5.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(accent)
        p.drawEllipse(QPointF(cx, 23), 2.3, 2.3)
        if not self._last:
            y = self.height() - 6.0
            chev = QPen(accent, 1.9)
            chev.setCapStyle(Qt.PenCapStyle.RoundCap)
            chev.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(chev)
            p.setBrush(Qt.BrushStyle.NoBrush)
            path = icons.make_path([(cx - 4.6, y - 3.6), (cx, y + 1.6),
                                (cx + 4.6, y - 3.6)])
            p.drawPath(path)
        p.end()


class StepCard(QFrame):
    def __init__(self, step, lang, on_click):
        super().__init__()
        self.setObjectName("card")
        self.node = step["node"]
        self._on_click = on_click
        self.shadow = QGraphicsDropShadowEffect(self)
        self.shadow.setBlurRadius(14)
        self.shadow.setOffset(0, 3)
        self.setGraphicsEffect(self.shadow)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 11)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        chip = QLabel(tr(lang, "step_n").format(n=step["order"]))
        chip.setObjectName("chip")
        chip.setFont(fonts.make_font(lang, pixel_size=13,
                                     weight=QFont.Weight.DemiBold))
        name = QLabel(str(step["name"]))
        name.setObjectName("fnchip")
        name.setFont(fonts.make_font(lang, pixel_size=13,
                                     weight=QFont.Weight.DemiBold))
        frag = QLabel(step["fragment"])
        frag.setObjectName("muted")
        frag.setWordWrap(True)
        frag.setFont(fonts.make_font(lang, pixel_size=13))
        head.addWidget(chip)
        head.addWidget(name)
        head.addWidget(frag, 1)
        lay.addLayout(head)
        body = QLabel(f"{tr(lang, 'step_computes')}: {step['text']}")
        body.setWordWrap(True)
        body.setFont(fonts.make_font(lang, pixel_size=14))
        lay.addWidget(body)
        if step["looks"]:
            looks = QLabel(f"{tr(lang, 'step_looks')}: {step['looks']}")
            looks.setWordWrap(True)
            looks.setObjectName("muted")
            looks.setFont(fonts.make_font(lang, pixel_size=13))
            lay.addWidget(looks)
        if step.get("no_dict"):
            nd = QLabel(tr(lang, "step_no_dict"))
            nd.setWordWrap(True)
            nd.setObjectName("muted")
            nd.setFont(fonts.make_font(lang, pixel_size=13))
            lay.addWidget(nd)
        self.result_label = QLabel("")
        self.result_label.setObjectName("result")
        self.result_label.setWordWrap(True)
        self.result_label.setFont(fonts.make_font(
            lang, pixel_size=14, weight=QFont.Weight.Medium,
            tabular=True))
        lay.addWidget(self.result_label)

    def mousePressEvent(self, event):
        self._on_click(self)
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.lang = self.settings.get("lang", "ja")
        self.theme_name = self.settings.get("theme", "blueprint")
        self.root = None
        self.src_text = ""
        self.expl = None
        self.kind = "unknown"
        self.code_result = None
        self.cards = []
        self.segments = []
        self.sample_edits = {}
        self.setWindowTitle(appinfo.display_name(self.lang))
        self.setWindowIcon(QIcon(os.path.join(fonts.assets_dir(), "icon.png")))
        self.resize(1240, 800)
        self._build_ui()
        self.apply_theme()
        self.retranslate()
        self.setAcceptDrops(True)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        header = QHBoxLayout()
        self.title_label = QLabel()
        self.title_label.setObjectName("title")
        self.tagline_label = QLabel()
        self.tagline_label.setObjectName("tagline")
        title_box = QVBoxLayout()
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.tagline_label)
        header.addLayout(title_box, 1)
        self.lang_combo = QComboBox()
        for code, name in LANGS:
            self.lang_combo.addItem(name, code)
        self.lang_combo.setCurrentIndex(
            [c for c, _ in LANGS].index(self.lang))
        self.lang_combo.currentIndexChanged.connect(self._on_lang)
        self.theme_btn = QPushButton()
        self.theme_btn.clicked.connect(self._toggle_theme)
        header.addWidget(self.lang_combo)
        header.addWidget(self.theme_btn)
        main.addLayout(header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        main.addWidget(splitter, 1)

        left = QWidget()
        left.setObjectName("root")
        ll = QVBoxLayout(left)
        self.input_label = QLabel()
        self.input_label.setObjectName("section")
        ll.addWidget(self.input_label)
        self.input_edit = QPlainTextEdit()
        self.input_edit.setAcceptDrops(True)
        self.input_edit.setFont(fonts.make_font(
            self.lang, pixel_size=14, families=fonts.MONO_FAMILIES))
        ll.addWidget(self.input_edit, 1)
        btn_row = QHBoxLayout()
        self.open_btn = QPushButton()
        self.open_btn.clicked.connect(self.open_file)
        self.paste_btn = QPushButton()
        self.paste_btn.clicked.connect(self.paste_clipboard)
        self.clear_btn = QPushButton()
        self.clear_btn.clicked.connect(lambda: self.input_edit.clear())
        self.analyze_btn = QPushButton()
        self.analyze_btn.setObjectName("primary")
        self.analyze_btn.clicked.connect(self.analyze)
        for b in (self.open_btn, self.paste_btn, self.clear_btn, self.analyze_btn):
            btn_row.addWidget(b)
        ll.addLayout(btn_row)
        self.type_chip = QLabel("")
        self.type_chip.setObjectName("chip")
        ll.addWidget(self.type_chip)
        export_row = QHBoxLayout()
        self.copy_btn = QPushButton()
        self.copy_btn.clicked.connect(self.export_copy)
        self.txt_btn = QPushButton()
        self.txt_btn.clicked.connect(lambda: self.export_file("txt"))
        self.md_btn = QPushButton()
        self.md_btn.clicked.connect(lambda: self.export_file("md"))
        for b in (self.copy_btn, self.txt_btn, self.md_btn):
            export_row.addWidget(b)
        ll.addLayout(export_row)
        self.status_label = QLabel("")
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        ll.addWidget(self.status_label)
        splitter.addWidget(left)

        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right = QWidget()
        right.setObjectName("root")
        self.rl = QVBoxLayout(right)
        self.rl.setSpacing(10)
        self.summary_title = QLabel()
        self.summary_title.setObjectName("section")
        self.rl.addWidget(self.summary_title)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("summary")
        self.summary_label.setWordWrap(True)
        self.rl.addWidget(self.summary_label)
        self.banner_label = QLabel("")
        self.banner_label.setObjectName("warn")
        self.banner_label.setWordWrap(True)
        self.banner_label.hide()
        self.rl.addWidget(self.banner_label)
        self.map_title = QLabel()
        self.map_title.setObjectName("section")
        self.rl.addWidget(self.map_title)
        map_scroll = QScrollArea()
        map_scroll.setWidgetResizable(False)
        self.schematic = SchematicWidget()
        self.schematic.block_clicked.connect(self._on_block_clicked)
        map_scroll.setWidget(self.schematic)
        map_scroll.setMinimumHeight(150)
        self.rl.addWidget(map_scroll)
        self.map_hint = QLabel("")
        self.map_hint.setObjectName("muted")
        self.rl.addWidget(self.map_hint)
        # samples
        self.samples_title = QLabel()
        self.samples_title.setObjectName("section")
        self.rl.addWidget(self.samples_title)
        self.samples_hint = QLabel("")
        self.samples_hint.setObjectName("muted")
        self.samples_hint.setWordWrap(True)
        self.rl.addWidget(self.samples_hint)
        self.samples_grid_host = QWidget()
        self.samples_grid = QGridLayout(self.samples_grid_host)
        self.samples_grid.setContentsMargins(0, 0, 0, 0)
        self.rl.addWidget(self.samples_grid_host)
        self.eval_btn = QPushButton()
        self.eval_btn.setObjectName("primary")
        self.eval_btn.clicked.connect(self.evaluate)
        self.rl.addWidget(self.eval_btn)
        # steps: each row carries its own flow-rail segment (drawn
        # line + node dot + chevron), so the rail stays continuous
        # and theme-coloured at any card height.
        self.steps_title = QLabel()
        self.steps_title.setObjectName("section")
        self.rl.addWidget(self.steps_title)
        self.steps_host = QWidget()
        self.steps_layout = QVBoxLayout(self.steps_host)
        self.steps_layout.setContentsMargins(0, 0, 0, 0)
        self.steps_layout.setSpacing(0)
        self.rl.addWidget(self.steps_host)
        # code view (outline / blocks / stats) - reused steps area alternative
        self.code_text = QPlainTextEdit()
        self.code_text.setReadOnly(True)
        self.code_text.setFont(fonts.make_font(
            self.lang, pixel_size=13.5, families=fonts.MONO_FAMILIES))
        self.code_text.hide()
        self.rl.addWidget(self.code_text)
        # risks
        self.risks_title = QLabel()
        self.risks_title.setObjectName("section")
        self.rl.addWidget(self.risks_title)
        self.risk_list = QListWidget()
        self.risk_list.itemClicked.connect(self._on_risk_clicked)
        self.rl.addWidget(self.risk_list)
        self.rl.addStretch(1)
        right_scroll.setWidget(right)
        splitter.addWidget(right_scroll)
        splitter.setSizes([430, 810])

    # -------------------------------------------------------------- settings
    def apply_theme(self):
        chev = os.path.join(
            fonts.assets_dir(),
            f"chev-down-{self.theme_name}.png").replace(os.sep, "/")
        self.setStyleSheet(qss(self.theme_name, chev))
        self.theme_btn.setText(
            tr(self.lang, "theme_paper") if self.theme_name == "blueprint"
            else tr(self.lang, "theme_blueprint"))
        self._refresh_icons()
        for seg in self.segments:
            seg.set_palette(THEMES[self.theme_name])
        self._style_cards()
        if self.root is not None and self.kind == "formula":
            self.schematic.set_model(self.root, self.src_text,
                                     THEMES[self.theme_name])
            self._build_risks(self.expl["risks"])
        elif self.code_result is not None:
            self._build_risks(self.code_result["risks"])

    def _refresh_icons(self):
        """(Re)assign the drawn vector icons, coloured for the
        current theme.  Called on startup and on every theme change
        so the line work always matches the palette."""
        t = THEMES[self.theme_name]
        ink, on_acc = t["ink"], t["on_accent"]
        size = QSize(18, 18)
        pairs = (
            (self.open_btn, icons.icon("folder", ink)),
            (self.paste_btn, icons.icon("clipboard", ink, accent=t["accent"])),
            (self.clear_btn, icons.icon("trash", ink, accent=t["accent"])),
            (self.analyze_btn, icons.icon("search", on_acc, accent=on_acc)),
            (self.copy_btn, icons.icon("copy", ink)),
            (self.txt_btn, icons.icon("doc", ink, accent=t["accent"])),
            (self.md_btn, icons.icon("save", ink, accent=t["accent"])),
            (self.eval_btn, icons.icon("sigma", on_acc)),
            (self.theme_btn, icons.icon("contrast", ink, accent=t["accent"])),
        )
        for btn, icn in pairs:
            btn.setIcon(icn)
            btn.setIconSize(size)

    def _apply_fonts(self):
        """Explicit role fonts for the headings: real weight faces
        plus a whisper of letter spacing on the title and section
        labels (the drafting-title look).  Sizes are duplicated in
        QSS; whichever cascade wins, the values agree."""
        lang = self.lang
        self.title_label.setFont(fonts.make_font(
            lang, pixel_size=24, weight=QFont.Weight.Bold, spacing=0.2))
        self.tagline_label.setFont(fonts.make_font(
            lang, pixel_size=13, weight=QFont.Weight.Medium))
        for lbl in (self.input_label, self.summary_title, self.map_title,
                    self.samples_title, self.steps_title, self.risks_title):
            lbl.setFont(fonts.make_font(
                lang, pixel_size=14, weight=QFont.Weight.Bold,
                spacing=0.7))

    def _style_cards(self):
        t = THEMES[self.theme_name]
        for card in self.cards:
            selected = card.property("selected") == "true"
            card.shadow.setColor(QColor(
                t["shadow_sel"] if selected else t["shadow"]))
            card.shadow.setBlurRadius(20 if selected else 14)

    def _toggle_theme(self):
        self.theme_name = "paper" if self.theme_name == "blueprint" else "blueprint"
        self.settings["theme"] = self.theme_name
        save_settings(self.settings)
        self.apply_theme()

    def _on_lang(self):
        self.lang = self.lang_combo.currentData()
        self.settings["lang"] = self.lang
        save_settings(self.settings)
        fonts.apply_language_font(QApplication.instance(), self.lang)
        self.setWindowTitle(appinfo.display_name(self.lang))
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.lang in RTL_LANGS
            else Qt.LayoutDirection.LeftToRight)
        self.retranslate()
        if self.kind in ("formula",) and self.root is not None:
            self.analyze()
        elif self.kind in ("vba", "python", "generic"):
            self.analyze()

    def retranslate(self):
        L, lang = tr, self.lang
        self.title_label.setText(appinfo.display_name(lang))
        self.tagline_label.setText(L(lang, "app_tagline"))
        self.input_label.setText(L(lang, "input_label"))
        self.open_btn.setText(L(lang, "open_file"))
        self.paste_btn.setText(L(lang, "paste"))
        self.clear_btn.setText(L(lang, "clear"))
        self.analyze_btn.setText(L(lang, "analyze"))
        self.copy_btn.setText(L(lang, "export_copy"))
        self.txt_btn.setText(L(lang, "export_txt"))
        self.md_btn.setText(L(lang, "export_md"))
        self.summary_title.setText(L(lang, "summary_title"))
        self.map_title.setText(L(lang, "map_title"))
        self.map_hint.setText(L(lang, "func_depth_color"))
        self.samples_title.setText(L(lang, "samples_title"))
        self.samples_hint.setText(L(lang, "samples_hint"))
        self.eval_btn.setText(L(lang, "evaluate"))
        self.steps_title.setText(L(lang, "steps_title"))
        self.risks_title.setText(L(lang, "risks_title"))
        self.input_edit.setPlaceholderText(L(lang, "input_placeholder"))
        self.theme_btn.setText(
            L(lang, "theme_paper") if self.theme_name == "blueprint"
            else L(lang, "theme_blueprint"))
        self._apply_fonts()

    # ---------------------------------------------------------------- input
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and os.path.isfile(path):
                self._load_file(path)
                break

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr(self.lang, "open_file"), "",
            "Text (*.txt *.bas *.cls *.frm *.py *.csv *.md);;All (*)")
        if path:
            self._load_file(path)

    def _load_file(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.input_edit.setPlainText(f.read())
            self.analyze()
        except OSError as e:
            self.status_label.setText(str(e))

    def paste_clipboard(self):
        self.input_edit.setPlainText(QGuiApplication.clipboard().text())
        self.analyze()

    # -------------------------------------------------------------- analyze
    def analyze(self):
        text = self.input_edit.toPlainText()
        if not text.strip():
            self.status_label.setText(tr(self.lang, "no_input"))
            return
        self.kind = codeexplain.detect_type(text)
        type_key = {"formula": "type_formula", "vba": "type_vba",
                    "python": "type_python", "generic": "type_generic",
                    "unknown": "type_unknown"}[self.kind]
        self.type_chip.setText(tr(self.lang, type_key))
        if self.kind == "formula":
            self._analyze_formula(text)
        else:
            self._analyze_code(text)

    def _clear_steps(self):
        while self.steps_layout.count():
            item = self.steps_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.cards = []
        self.segments = []

    def _analyze_formula(self, text):
        self.banner_label.hide()
        self.code_text.hide()
        try:
            self.root, self.src_text = fxengine.parse_formula(text)
        except fxengine.FormulaError as e:
            self.summary_label.setText(
                f"{tr(self.lang, 'parse_error')}: {e.message}")
            self.root = None
            return
        self.expl = fxexplain.explain_formula(self.root, self.src_text, self.lang)
        self.summary_label.setText(self.expl["summary"])
        self.schematic.set_model(self.root, self.src_text, THEMES[self.theme_name])
        self._build_samples(self.expl["refs"])
        self._build_steps()
        self._build_risks(self.expl["risks"])
        self.evaluate()

    def _build_samples(self, refs):
        while self.samples_grid.count():
            item = self.samples_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sample_edits = {}
        if not refs:
            lbl = QLabel(tr(self.lang, "refs_none"))
            lbl.setObjectName("muted")
            self.samples_grid.addWidget(lbl, 0, 0)
            return
        for i, ref in enumerate(refs):
            lbl = QLabel(ref["full"])
            lbl.setFont(fonts.make_font(self.lang, pixel_size=14,
                                        weight=QFont.Weight.Medium,
                                        tabular=True))
            edit = QLineEdit()
            edit.setMinimumWidth(220)
            self.samples_grid.addWidget(lbl, i, 0)
            self.samples_grid.addWidget(edit, i, 1)
            self.sample_edits[fxengine.ref_key(ref)] = (edit, ref)

    def _build_steps(self):
        self._clear_steps()
        steps = self.expl["steps"]
        for i, step in enumerate(steps):
            last = i == len(steps) - 1
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0 if last else 10)
            rl.setSpacing(2)
            seg = FlowSegment(THEMES[self.theme_name])
            seg.set_last(last)
            card = StepCard(step, self.lang, self._on_card_clicked)
            rl.addWidget(seg)
            rl.addWidget(card, 1)
            self.steps_layout.addWidget(row)
            self.cards.append(card)
            self.segments.append(seg)
        self._style_cards()

    def _build_risks(self, risks):
        self.risk_list.clear()
        self._risk_items = []
        if not risks:
            item = QListWidgetItem(tr(self.lang, "no_risks"))
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setIcon(icons.icon(
                "check", THEMES[self.theme_name]["accent"], size=16))
            self.risk_list.addItem(item)
            return
        warn_icon = icons.icon(
            "warn", THEMES[self.theme_name]["warn"], size=16)
        for r in risks:
            if "detail" in r:
                label = f"{r['title']} — {r['detail']}"
            else:
                label = f"L{r.get('line', '?')} {r['title']}: {r.get('fragment', '')}"
            item = QListWidgetItem(label)
            item.setIcon(warn_icon)
            self.risk_list.addItem(item)
            self._risk_items.append(r)

    def _analyze_code(self, text):
        self.root = None
        self.schematic.set_model(None, "", THEMES[self.theme_name])
        self._clear_steps()
        while self.samples_grid.count():
            item = self.samples_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sample_edits = {}
        res = codeexplain.explain_code(text, self.kind, self.lang)
        self.code_result = res
        self.banner_label.setText(tr(self.lang, "draft_banner"))
        self.banner_label.show()
        self.summary_label.setText(
            f"{tr(self.lang, 'stat_lines')}: {res['stats']['lines']} / "
            f"{tr(self.lang, 'stat_procs')}: {res['stats']['procs']} / "
            f"{tr(self.lang, 'stat_loops')}: {res['stats']['loops']} / "
            f"{tr(self.lang, 'stat_nesting')}: {res['stats']['nesting']}")
        out = []
        if res["procedures"]:
            out.append("## " + tr(self.lang, "code_outline"))
            for p in res["procedures"]:
                line = f"  L{p['line']}  {p['kind']}  {p['name']}"
                if p.get("purpose"):
                    line += f"  — {p['purpose']} ({tr(self.lang, 'purpose_guess')})"
                out.append(line)
            out.append("")
        out.append("## " + tr(self.lang, "code_blocks"))
        for b in res["blocks"]:
            kind_txt = tr(self.lang, f"blk_{b['kind']}")
            out.append(f"  L{b['line']}  [{kind_txt}]  {b['source']}")
        self.code_text.setPlainText("\n".join(out))
        self.code_text.show()
        self._build_risks(res["risks"])

    # ------------------------------------------------------------- evaluate
    def evaluate(self):
        if self.kind != "formula" or self.root is None or self.expl is None:
            return
        env = {}
        for key, (edit, ref) in self.sample_edits.items():
            txt = edit.text()
            if txt.strip() == "":
                continue
            env[key] = parse_grid(txt)
        ev = fxeval.Evaluator(env)
        try:
            ev.evaluate_all(self.root)
        except fxeval.Unavailable:
            pass
        for card in self.cards:
            node = card.node
            if id(node) not in ev.results:
                card.result_label.setText("")
                continue
            v = ev.results[id(node)]
            if isinstance(v, fxeval.Unavailable):
                reason = tr(self.lang, f"eval_reason_{v.reason}")
                card.result_label.setText(
                    f"{tr(self.lang, 'step_result')}: "
                    f"{tr(self.lang, 'eval_unavailable')} ({reason})")
            else:
                card.result_label.setText(
                    f"{tr(self.lang, 'step_result')}: {fxeval.format_value(v)}")

    # ------------------------------------------------------------ selection
    def _on_card_clicked(self, card):
        for c in self.cards:
            c.setProperty("selected", "true" if c is card else "false")
            c.style().unpolish(c)
            c.style().polish(c)
        self._style_cards()
        self.schematic.select_node(card.node)

    def _on_block_clicked(self, node_id):
        for c in self.cards:
            if id(c.node) == node_id:
                self._on_card_clicked(c)
                break

    def _on_risk_clicked(self, item):
        idx = self.risk_list.row(item)
        if not hasattr(self, "_risk_items") or idx >= len(self._risk_items):
            return
        r = self._risk_items[idx]
        if self.kind == "formula" and "start" in r:
            cursor = self.input_edit.textCursor()
            # input may include a leading '=' that the parser stripped;
            # spans are relative to the stripped text.
            base = 1 if self.input_edit.toPlainText().lstrip().startswith("=") else 0
            cursor.setPosition(base + r["start"])
            cursor.setPosition(base + r["end"], QTextCursor.MoveMode.KeepAnchor)
            self.input_edit.setTextCursor(cursor)
            self.input_edit.setFocus()
            if r.get("node") is not None:
                self.schematic.select_node(r["node"])

    # --------------------------------------------------------------- export
    def explanation_text(self, md=False):
        lang = self.lang
        lines = []
        title = appinfo.display_name(lang)
        lines.append(f"# {title}" if md else title)
        lines.append("")
        if self.kind == "formula" and self.expl:
            lines.append(("## " if md else "") + tr(lang, "summary_title"))
            lines.append(self.expl["summary"])
            lines.append("")
            lines.append(("## " if md else "") + tr(lang, "steps_title"))
            for s in self.expl["steps"]:
                lines.append(
                    f"{s['order']}. [{s['name']}] {s['fragment']}")
                lines.append(f"   {tr(lang, 'step_computes')}: {s['text']}")
                if s["looks"]:
                    lines.append(f"   {tr(lang, 'step_looks')}: {s['looks']}")
            lines.append("")
            lines.append(("## " if md else "") + tr(lang, "risks_title"))
            if self.expl["risks"]:
                for r in self.expl["risks"]:
                    lines.append(f"- {r['title']}: {r['detail']}")
            else:
                lines.append(tr(lang, "no_risks"))
        elif self.code_result:
            lines.append(tr(lang, "draft_banner"))
            lines.append(self.code_text.toPlainText())
            lines.append("")
            lines.append(("## " if md else "") + tr(lang, "risks_title"))
            for r in self.code_result["risks"]:
                lines.append(f"- L{r['line']} {r['title']}: {r['fragment']}")
        return "\n".join(lines)

    def export_copy(self):
        QGuiApplication.clipboard().setText(self.explanation_text())
        self.status_label.setText(tr(self.lang, "copied"))

    def export_file(self, ext):
        path, _ = QFileDialog.getSaveFileName(
            self, tr(self.lang, "saved"), f"explanation.{ext}",
            f"*.{ext}")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.explanation_text(md=(ext == "md")))
            self.status_label.setText(tr(self.lang, "saved"))


def main():
    app = QApplication(sys.argv)
    fonts.register_fonts()
    settings = load_settings()
    fonts.apply_language_font(app, settings.get("lang", "ja"))
    win = MainWindow()
    if win.lang in RTL_LANGS:
        win.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
