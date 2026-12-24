"""Crisp runtime-painted line icons matching Studio_Modern_UI reference boards."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer

NAV_COLOR = "#303749"
INDIGO = "#5545E8"


def make_icon(name: str, color: str = NAV_COLOR, size: int = 19) -> QIcon:
    """Paint sharp 2x HiDPI line icons matching the Studio Modern UI stroke language."""
    # Map legacy alias names cleanly
    aliases = {
        "connect": "radio",
        "notepad": "note",
        "whiteboard": "pen",
        "files": "file",
        "history": "clock",
        "settings": "gear",
        "todo": "check",
    }
    key = aliases.get(name, name)

    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 12.0, size / 12.0)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def line(x, y, x2, y2):
        p.drawLine(QPointF(x, y), QPointF(x2, y2))

    def rect(x, y, w, h, r=2):
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def ellipse(x, y, w, h):
        p.drawEllipse(QRectF(x, y, w, h))

    def poly(points):
        p.drawPolyline(QPolygonF([QPointF(*v) for v in points]))

    if key == "home":
        poly([(3, 11), (12, 3), (21, 11)])
        poly([(5, 10), (5, 21), (10, 21), (10, 15), (14, 15), (14, 21), (19, 21), (19, 10)])
    elif key == "screen":
        rect(2, 4, 20, 13)
        line(12, 17, 12, 21)
        line(8, 21, 16, 21)
    elif key == "folder":
        poly([(2, 20), (2, 5), (9, 5), (12, 8), (22, 8), (22, 20), (2, 20)])
    elif key in ("note", "file"):
        poly([(5, 2), (14, 2), (20, 8), (20, 22), (5, 22), (5, 2)])
        poly([(14, 2), (14, 8), (20, 8)])
        line(8, 12, 17, 12)
        line(8, 16, 17, 16)
    elif key == "check":
        rect(3, 4, 18, 17)
        poly([(7, 12), (10, 15), (17, 8)])
    elif key == "code":
        poly([(8, 7), (3, 12), (8, 17)])
        poly([(16, 7), (21, 12), (16, 17)])
        line(14, 5, 10, 19)
    elif key == "chat":
        poly([(3, 4), (21, 4), (21, 17), (10, 17), (5, 21), (5, 17), (3, 17), (3, 4)])
        for x in (7, 12, 17):
            ellipse(x - 0.5, 10, 1, 1)
    elif key == "clock":
        ellipse(3, 3, 18, 18)
        poly([(12, 7), (12, 12), (16, 15)])
    elif key == "pen":
        poly([(3, 21), (4, 15), (16, 3), (21, 8), (9, 20), (3, 21)])
        line(14, 5, 19, 10)
    elif key == "radio":
        ellipse(10, 10, 4, 4)
        p.drawArc(QRectF(5, 5, 14, 14), -70 * 16, 140 * 16)
        p.drawArc(QRectF(5, 5, 14, 14), 110 * 16, 140 * 16)
        p.drawArc(QRectF(1, 1, 22, 22), -65 * 16, 130 * 16)
        p.drawArc(QRectF(1, 1, 22, 22), 115 * 16, 130 * 16)
    elif key == "link":
        poly([(10, 15), (7, 18), (3, 14), (8, 9), (11, 9)])
        poly([(14, 9), (17, 6), (21, 10), (16, 15), (13, 15)])
        line(8, 16, 16, 8)
    elif key == "gear":
        ellipse(5, 5, 14, 14)
        ellipse(9, 9, 6, 6)
        for a, b, c, d in [
            (12, 2, 12, 5), (12, 19, 12, 22), (2, 12, 5, 12), (19, 12, 22, 12),
            (5, 5, 3, 3), (19, 19, 21, 21), (5, 19, 3, 21), (19, 5, 21, 3),
        ]:
            line(a, b, c, d)
    elif key == "shield":
        poly([(12, 2), (21, 6), (20, 15), (12, 22), (4, 15), (3, 6), (12, 2)])
        poly([(8, 12), (11, 15), (16, 9)])
    elif key == "cap":
        poly([(2, 9), (12, 4), (22, 9), (12, 14), (2, 9)])
        poly([(6, 11), (6, 17), (12, 20), (18, 17), (18, 11)])
    elif key == "logout":
        poly([(9, 21), (4, 21), (4, 3), (9, 3)])
        poly([(16, 17), (21, 12), (16, 7)])
        line(21, 12, 9, 12)
    elif key == "menu":
        line(3, 6, 21, 6)
        line(3, 12, 21, 12)
        line(3, 18, 21, 18)
    else:
        line(4, 12, 20, 12)
        line(12, 4, 12, 20)

    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


def make_brand_badge(size: int = 34) -> QPixmap:
    """Indigo rounded square badge containing white graduation cap mark."""
    pix = QPixmap(size * 2, size * 2)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(INDIGO))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(2, 2, size * 2 - 4, size * 2 - 4), 14, 14)
    cap_pm = make_icon("cap", "#FFFFFF", int(size * 0.62)).pixmap(int(size * 0.62), int(size * 0.62))
    cap_pm.setDevicePixelRatio(1)
    # Draw centered
    p.drawPixmap(
        QRectF(size * 0.34, size * 0.34, size * 1.32, size * 1.32),
        cap_pm,
        QRectF(cap_pm.rect()),
    )
    p.end()
    pix.setDevicePixelRatio(2)
    return pix


def make_google_icon(size: int = 18) -> QIcon:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 48 48">'
        '<path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>'
        '<path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>'
        '<path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>'
        '<path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>'
        '</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    renderer.render(p, QRectF(0, 0, size * 2, size * 2))
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)
