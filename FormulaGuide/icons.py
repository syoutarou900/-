# -*- coding: utf-8 -*-
"""QPainter-drawn vector icons.

Every icon is drawn with fine line work on a 24x24 drafting grid
(consistent 1.7-unit stroke, round caps and joins) and rasterised at
2x so it stays crisp at any display size.  Font glyphs (arrows,
triangles, warning signs, check marks) are never used for UI icon
work: on some systems -- notably Wine with the bundled fonts -- those
glyphs render as tofu boxes or smeared substitutes, while drawn
paths always render exactly as designed.  The line style matches the
app's blueprint / drafting-table aesthetic.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_GRID = 24.0
_STROKE = 1.7


def _pen(color, width=_STROKE):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def make_path(points, close=False):
    path = QPainterPath()
    path.moveTo(QPointF(*points[0]))
    for pt in points[1:]:
        path.lineTo(QPointF(*pt))
    if close:
        path.closeSubpath()
    return path


def _draw_folder(p, color, accent):
    p.setPen(_pen(color))
    p.setBrush(Qt.BrushStyle.NoBrush)
    body = make_path([(3.0, 6.2), (9.2, 6.2), (11.2, 8.8), (21.0, 8.8),
                  (21.0, 18.4), (3.0, 18.4)], close=True)
    p.drawPath(body)
    p.drawLine(QPointF(3.0, 8.8), QPointF(21.0, 8.8))


def _draw_clipboard(p, color, accent):
    p.setPen(_pen(color))
    p.drawRoundedRect(QRectF(6.8, 4.6, 10.4, 16.6), 2.0, 2.0)
    p.drawRoundedRect(QRectF(9.4, 2.7, 5.2, 3.6), 1.4, 1.4)
    p.setPen(_pen(accent or color, 1.5))
    p.drawLine(QPointF(9.7, 11.2), QPointF(14.3, 11.2))
    p.drawLine(QPointF(9.7, 14.8), QPointF(14.3, 14.8))


def _draw_trash(p, color, accent):
    p.setPen(_pen(color))
    p.drawLine(QPointF(4.4, 6.4), QPointF(19.6, 6.4))
    p.drawRoundedRect(QRectF(9.6, 3.4, 4.8, 2.8), 1.2, 1.2)
    body = make_path([(6.4, 6.4), (7.3, 19.8), (16.7, 19.8), (17.6, 6.4)])
    p.drawPath(body)
    p.setPen(_pen(accent or color, 1.5))
    p.drawLine(QPointF(10.3, 9.8), QPointF(10.7, 16.6))
    p.drawLine(QPointF(13.7, 9.8), QPointF(13.3, 16.6))


def _draw_search(p, color, accent):
    p.setPen(_pen(color, 1.9))
    p.drawEllipse(QPointF(10.4, 10.4), 6.1, 6.1)
    p.setPen(_pen(accent or color, 2.3))
    p.drawLine(QPointF(15.0, 15.0), QPointF(20.4, 20.4))


def _draw_copy(p, color, accent):
    p.setPen(_pen(color))
    p.drawRoundedRect(QRectF(8.6, 8.6, 11.6, 12.2), 2.0, 2.0)
    p.drawRoundedRect(QRectF(3.8, 3.2, 11.6, 12.2), 2.0, 2.0)


def _draw_save(p, color, accent):
    p.setPen(_pen(color))
    p.drawRoundedRect(QRectF(4.2, 4.2, 15.6, 15.6), 2.0, 2.0)
    p.setPen(_pen(accent or color, 1.5))
    p.drawLine(QPointF(7.6, 4.2), QPointF(7.6, 10.2))
    p.drawLine(QPointF(16.4, 4.2), QPointF(16.4, 10.2))
    p.drawLine(QPointF(7.6, 10.2), QPointF(16.4, 10.2))
    p.drawRoundedRect(QRectF(7.2, 13.6, 9.6, 6.2), 1.2, 1.2)


def _draw_doc(p, color, accent):
    p.setPen(_pen(color))
    body = make_path([(6.2, 3.2), (14.6, 3.2), (18.6, 7.2), (18.6, 20.8),
                  (6.2, 20.8)], close=True)
    p.drawPath(body)
    p.drawPath(make_path([(14.6, 3.2), (14.6, 7.2), (18.6, 7.2)]))
    p.setPen(_pen(accent or color, 1.5))
    p.drawLine(QPointF(8.9, 12.4), QPointF(15.9, 12.4))
    p.drawLine(QPointF(8.9, 15.8), QPointF(13.4, 15.8))


def _draw_sigma(p, color, accent):
    p.setPen(_pen(color, 1.9))
    p.drawPath(make_path([(17.6, 5.0), (8.2, 5.0), (13.8, 12.0),
                      (8.2, 19.0), (17.6, 19.0)]))


def _draw_contrast(p, color, accent):
    p.setPen(_pen(color))
    p.drawEllipse(QPointF(12.0, 12.0), 8.4, 8.4)
    half = QPainterPath()
    half.moveTo(12.0, 3.6)
    half.arcTo(QRectF(3.6, 3.6, 16.8, 16.8), 90.0, -180.0)
    half.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent or color))
    p.drawPath(half)


def _draw_warn(p, color, accent):
    p.setPen(_pen(color, 1.8))
    tri = make_path([(12.0, 4.2), (21.0, 19.6), (3.0, 19.6)], close=True)
    p.drawPath(tri)
    p.setPen(_pen(color, 1.9))
    p.drawLine(QPointF(12.0, 9.6), QPointF(12.0, 14.2))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(12.0, 16.9), 1.05, 1.05)


def _draw_chev_down(p, color, accent):
    p.setPen(_pen(color, 2.1))
    p.drawPath(make_path([(5.8, 9.2), (12.0, 15.4), (18.2, 9.2)]))


def _draw_check(p, color, accent):
    p.setPen(_pen(color, 2.1))
    p.drawPath(make_path([(4.8, 12.6), (9.9, 17.8), (19.2, 6.8)]))


_DRAWERS = {
    "folder": _draw_folder,
    "clipboard": _draw_clipboard,
    "trash": _draw_trash,
    "search": _draw_search,
    "copy": _draw_copy,
    "save": _draw_save,
    "doc": _draw_doc,
    "sigma": _draw_sigma,
    "contrast": _draw_contrast,
    "warn": _draw_warn,
    "chev_down": _draw_chev_down,
    "check": _draw_check,
}


def pixmap(name, color, *, accent=None, px=48):
    """Rasterise icon `name` at `px` device pixels (2x of a 24 grid
    slot by default) with antialiasing on."""
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(px / _GRID, px / _GRID)
    _DRAWERS[name](p, color, accent)
    p.end()
    return pm


def icon(name, color, *, accent=None, size=20):
    """A QIcon for a button of logical `size`, drawn at 2x for
    crispness on high-DPI displays."""
    pm = pixmap(name, color, accent=accent, px=size * 2)
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def save_png(name, color, path, *, accent=None, px=72):
    """Write an icon PNG to disk (used for the combo-box chevron,
    which Qt stylesheets can only take from a file)."""
    pixmap(name, color, accent=accent, px=px).save(path, "PNG")
