# -*- coding: utf-8 -*-
"""Anatomy map: the formula drawn like a technical schematic.

Each function/operator becomes a rounded block; nesting is shown by
containment, blocks are coloured by depth, and a subtle drafting
grid is drawn behind everything.  Clicking a block emits
block_clicked(node_id) so the matching step card can be highlighted.
The map is always laid out left-to-right / top-to-bottom in the same
structural way regardless of UI language direction (the surrounding
containers mirror for RTL, the schematic itself stays readable).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor, QFont, QLinearGradient, QPainter, QPen,
)
from PySide6.QtWidgets import QWidget

import fonts
from fxengine import children

_PAD_X = 10
_PAD_TOP = 27
_PAD_BOT = 9
_GAP = 8
_LEAF_H = 27
_FONT = None


def _font():
    global _FONT
    if _FONT is None:
        _FONT = fonts.make_font("en", pixel_size=13,
                                weight=QFont.Weight.Medium, tabular=True)
    return _FONT


class _Box:
    __slots__ = ("node", "label", "kids", "w", "h", "x", "y", "depth")

    def __init__(self, node, label, depth):
        self.node = node
        self.label = label
        self.kids = []
        self.w = self.h = self.x = self.y = 0
        self.depth = depth


def _label_for(node, src):
    t = node["type"]
    if t == "func":
        return node["name"]
    if t == "binop":
        return node["op"]
    if t == "unop":
        return node["op"]
    return src[node["start"]:node["end"]]


def _build(node, src, depth):
    box = _Box(node, _label_for(node, src), depth)
    if node["type"] in ("func", "binop", "unop", "paren"):
        inner = node["operand"] if node["type"] == "paren" else node
        for c in children(inner):
            box.kids.append(_build(c, src, depth + 1))
    return box


def _measure(box, fm):
    if not box.kids:
        box.w = fm.horizontalAdvance(box.label) + 2 * _PAD_X
        box.h = _LEAF_H
        return
    for k in box.kids:
        _measure(k, fm)
    inner_w = sum(k.w for k in box.kids) + _GAP * (len(box.kids) - 1)
    label_w = fm.horizontalAdvance(box.label) + 2 * _PAD_X
    box.w = max(inner_w + 2 * _PAD_X, label_w)
    box.h = _PAD_TOP + max(k.h for k in box.kids) + _PAD_BOT


def _place(box, x, y):
    box.x, box.y = x, y
    cx = x + _PAD_X
    cy = y + _PAD_TOP if box.kids else y
    for k in box.kids:
        _place(k, cx, cy)
        cx += k.w + _GAP


class SchematicWidget(QWidget):
    block_clicked = Signal(int)  # id(node)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._root_box = None
        self._theme = None
        self._selected = None
        self.setMinimumHeight(120)

    def set_model(self, root_node, src, theme):
        self._theme = theme
        if root_node is None:
            self._root_box = None
            self.setMinimumSize(0, 120)
            self.update()
            return
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(_font())
        self._root_box = _build(root_node, src, 0)
        _measure(self._root_box, fm)
        _place(self._root_box, 8, 8)
        self.setMinimumSize(self._root_box.w + 16, self._root_box.h + 16)
        self.resize(self.minimumSize())
        self.update()

    def select_node(self, node):
        self._selected = id(node) if node is not None else None
        self.update()

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        t = self._theme or {}
        bg = QColor(t.get("bg", "#0d2b52"))
        p.fillRect(self.rect(), bg)
        # drafting grid: fine minor lines, stronger major lines every
        # five cells -- classic graph-paper drafting sheet.
        grid = QColor(t.get("grid", "rgba(120,180,255,0.10)"))
        major = QColor(grid)
        major.setAlpha(min(255, int(grid.alpha() * 2.4)))
        step = 24
        p.setPen(QPen(grid, 1))
        for x in range(0, self.width(), step):
            if x % (step * 5):
                p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step):
            if y % (step * 5):
                p.drawLine(0, y, self.width(), y)
        p.setPen(QPen(major, 1))
        for x in range(0, self.width(), step * 5):
            p.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), step * 5):
            p.drawLine(0, y, self.width(), y)
        self._draw_sheet_frame(p, t)
        if self._root_box is not None:
            self._draw_box(p, self._root_box)
        p.end()

    def _draw_sheet_frame(self, p, t):
        """A thin sheet border with corner registration ticks, like
        the edge of a drafting sheet."""
        line = QColor(t.get("line", "#3f74b8"))
        frame_pen = QColor(line)
        frame_pen.setAlpha(110)
        p.setPen(QPen(frame_pen, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        w, h = self.width(), self.height()
        p.drawRoundedRect(QRectF(3.5, 3.5, w - 7, h - 7), 6, 6)
        tick = QColor(t.get("accent", "#37c8f5"))
        tick.setAlpha(170)
        p.setPen(QPen(tick, 1.6))
        m, ln = 10, 11  # inset, tick length
        for cx, cy, dx, dy in ((m, m, 1, 1), (w - m, m, -1, 1),
                               (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            p.drawLine(QPointF(cx, cy), QPointF(cx + dx * ln, cy))
            p.drawLine(QPointF(cx, cy), QPointF(cx, cy + dy * ln))

    def _draw_box(self, p, box):
        t = self._theme or {}
        colors = t.get("depth_colors", ["#1468b4"])
        fill = QColor(colors[min(box.depth, len(colors) - 1)])
        border = QColor(t.get("block_border", "#7fd0f2"))
        selected = (self._selected is not None
                    and id(box.node) == self._selected)
        rect = QRectF(box.x, box.y, box.w, box.h)
        if selected:
            glow = QColor(t.get("accent2", "#ffd166"))
            p.setPen(QPen(glow, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect.adjusted(-3.5, -3.5, 3.5, 3.5), 11, 11)
            border = glow
        # soft vertical gradient so blocks read as drafted plates,
        # lighter at the top edge like ink under a lamp.
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, fill.lighter(118))
        grad.setColorAt(1.0, fill.darker(106))
        p.setBrush(grad)
        p.setPen(QPen(border, 2 if selected else 1.5))
        p.drawRoundedRect(rect, 9, 9)
        p.setPen(QColor(t.get("block_text", "#ffffff")))
        p.setFont(_font())
        if box.kids:
            p.drawText(int(box.x) + _PAD_X, int(box.y) + 18, box.label)
            # drafting rule under the block's title line
            rule = QColor(border)
            rule.setAlpha(110)
            p.setPen(QPen(rule, 1))
            ry = box.y + _PAD_TOP - 5
            p.drawLine(QPointF(box.x + _PAD_X, ry),
                       QPointF(box.x + box.w - _PAD_X, ry))
        else:
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, box.label)
        if selected:
            # revision-dot marker on the top-left corner
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.get("accent2", "#ffd166")))
            p.drawEllipse(QPointF(box.x, box.y), 3.2, 3.2)
        for k in box.kids:
            self._draw_box(p, k)

    # -- interaction -----------------------------------------------------------
    def _hit(self, box, x, y):
        if box is None:
            return None
        if not (box.x <= x <= box.x + box.w and box.y <= y <= box.y + box.h):
            return None
        for k in box.kids:
            hit = self._hit(k, x, y)
            if hit is not None:
                return hit
        return box

    def mousePressEvent(self, event):
        if self._root_box is not None:
            hit = self._hit(self._root_box, event.position().x(),
                            event.position().y())
            if hit is not None:
                self._selected = id(hit.node)
                self.update()
                self.block_clicked.emit(id(hit.node))
        super().mousePressEvent(event)
