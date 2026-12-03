# -*- coding: utf-8 -*-
"""Two one-of-a-kind themes: "Blueprint" and "Draft paper".

Blueprint: deep drafting blue, cyan/white line work, subtle grid.
Draft paper: warm light paper, ink-blue lines.
The schematic widget reads its colours from THEMES as well.

The QSS is a small design system: real weight roles (600 for
controls, 700 for headings and the primary action), generous padding,
10-12px radii, fine 1px line work with subtle vertical gradients so
controls read as drafted instruments rather than default Qt widgets,
and fully styled hover / pressed / disabled / focus states, combo
drop-downs (with a drawn chevron, never a font glyph) and thin
rounded scrollbars.
"""

THEMES = {
    "blueprint": {
        "bg": "#0d2b52", "panel": "#123a6b", "panel2": "#0a2142",
        "ink": "#eaf4ff", "muted": "#9db9dd", "line": "#3f74b8",
        "accent": "#37c8f5", "accent2": "#ffd166", "danger": "#ff7a7a",
        "warn": "#ffb35c", "chip": "#1b4a85",
        "grid": "rgba(120,180,255,0.10)",
        "depth_colors": ["#0b3d91", "#0f55a3", "#1468b4", "#1a7cc4",
                         "#2391d3", "#35a6e0", "#55bcec", "#7fd0f2"],
        "block_text": "#eaf4ff", "block_border": "#7fd0f2",
        "input_bg": "#0a2142", "card": "#123a6b",
        # polish-pass additions
        "on_accent": "#052a4a",
        "accent_hi": "#63dcf8", "accent_lo": "#17a6dc",
        "btn_hi": "#1a4a85", "btn_lo": "#123664",
        "btn_pressed": "#0d2a57",
        "shadow": "rgba(2,10,26,120)", "shadow_sel": "rgba(255,209,102,150)",
    },
    "paper": {
        "bg": "#f6f1e7", "panel": "#fffdf6", "panel2": "#efe7d6",
        "ink": "#1d2a3a", "muted": "#5d6b7a", "line": "#b9c6d4",
        "accent": "#1256a0", "accent2": "#b7791f", "danger": "#b3261e",
        "warn": "#9a6206", "chip": "#dcebfb",
        "grid": "rgba(18,86,160,0.07)",
        "depth_colors": ["#1256a0", "#2a6cb3", "#4282c4", "#5f99d2",
                         "#7fb0dd", "#a0c6e8", "#c2dbf2", "#dceefb"],
        "block_text": "#10233c", "block_border": "#1256a0",
        "input_bg": "#fffdf6", "card": "#fffdf6",
        # polish-pass additions
        "on_accent": "#ffffff",
        "accent_hi": "#2a6cb3", "accent_lo": "#0d4a85",
        "btn_hi": "#fffefa", "btn_lo": "#f1e9d7",
        "btn_pressed": "#e7dcc2",
        "shadow": "rgba(93,80,50,55)", "shadow_sel": "rgba(183,121,31,120)",
    },
}


def qss(theme_name, chev_path=""):
    t = THEMES[theme_name]
    return f"""
QMainWindow, QWidget#root {{ background: {t['bg']}; }}
QWidget {{ color: {t['ink']}; font-size: 14px; }}
QLabel#title {{ font-size: 23px; font-weight: 700; }}
QLabel#tagline {{ color: {t['muted']}; font-size: 12.5px; font-weight: 500; }}
QLabel#section {{ font-size: 13.5px; font-weight: 700; color: {t['accent']};
  padding: 3px 0 1px 0; }}
QLabel#summary {{ background: {t['panel']}; border: 1px solid {t['line']};
  border-radius: 12px; padding: 13px 15px; font-size: 14.5px; }}
QPlainTextEdit, QTextEdit, QLineEdit {{
  background: {t['input_bg']}; color: {t['ink']};
  border: 1px solid {t['line']}; border-radius: 10px; padding: 7px 9px;
  selection-background-color: {t['chip']}; selection-color: {t['ink']}; }}
QPlainTextEdit:focus, QTextEdit:focus, QLineEdit:focus {{
  border-color: {t['accent']}; }}
QPushButton {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {t['btn_hi']}, stop:1 {t['btn_lo']});
  color: {t['ink']}; border: 1px solid {t['line']};
  border-radius: 10px; padding: 8px 16px;
  font-size: 13.5px; font-weight: 600; }}
QPushButton:hover {{ border-color: {t['accent']}; }}
QPushButton:pressed {{ background: {t['btn_pressed']}; }}
QPushButton:disabled {{ color: {t['muted']}; background: {t['panel2']};
  border-color: {t['line']}; }}
QPushButton:focus {{ border-color: {t['accent2']}; }}
QPushButton#primary {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {t['accent_hi']}, stop:1 {t['accent_lo']});
  color: {t['on_accent']}; border: 1px solid {t['accent_lo']};
  font-weight: 700; }}
QPushButton#primary:hover {{ border-color: {t['accent2']}; }}
QPushButton#primary:pressed {{ background: {t['accent_lo']}; }}
QPushButton#primary:disabled {{ color: {t['muted']};
  background: {t['panel2']}; border-color: {t['line']}; }}
QComboBox {{
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 {t['btn_hi']}, stop:1 {t['btn_lo']});
  border: 1px solid {t['line']}; border-radius: 10px;
  padding: 6px 10px; font-size: 13.5px; font-weight: 500; }}
QComboBox:hover {{ border-color: {t['accent']}; }}
QComboBox::drop-down {{ subcontrol-origin: padding;
  subcontrol-position: top right; width: 24px; border: none; }}
QComboBox::down-arrow {{ image: url("{chev_path}");
  width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: {t['panel']};
  border: 1px solid {t['line']}; color: {t['ink']};
  selection-background-color: {t['chip']}; selection-color: {t['ink']};
  outline: 0; padding: 4px; }}
QFrame#card {{ background: {t['card']}; border: 1px solid {t['line']};
  border-radius: 12px; }}
QFrame#card[selected="true"] {{ border: 2px solid {t['accent2']}; }}
QLabel#chip {{ background: {t['chip']}; border-radius: 9px;
  padding: 3px 10px; font-weight: 700; font-size: 12.5px; }}
QLabel#fnchip {{ background: {t['accent']}; color: {t['on_accent']};
  border-radius: 9px; padding: 3px 10px;
  font-weight: 700; font-size: 12.5px; }}
QLabel#warn {{ color: {t['warn']}; font-weight: 700; }}
QLabel#danger {{ color: {t['danger']}; font-weight: 700; }}
QLabel#muted {{ color: {t['muted']}; }}
QScrollArea {{ border: none; background: transparent; }}
QSplitter::handle {{ background: {t['line']}; width: 2px; height: 2px; }}
QListWidget {{ background: {t['input_bg']}; border: 1px solid {t['line']};
  border-radius: 10px; padding: 4px; font-size: 13.5px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 7px; }}
QListWidget::item:selected {{ background: {t['chip']}; color: {t['ink']}; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t['line']};
  border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {t['accent']}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t['line']};
  border-radius: 4px; min-width: 32px; }}
QScrollBar::handle:horizontal:hover {{ background: {t['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QToolTip {{ background: {t['panel']}; color: {t['ink']};
  border: 1px solid {t['line']}; padding: 5px 8px; }}
QCheckBox, QRadioButton {{ spacing: 6px; }}
"""
