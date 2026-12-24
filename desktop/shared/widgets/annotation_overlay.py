"""Transparent Digital Pen & Screen Annotation Overlay.

Supports mouse, touchscreen, and stylus (QTabletEvent) input.
Operates in normalized [0..1] coordinates so drawings align accurately across any window resolution!
Never modifies underlying source code on the student's laptop.
"""

from __future__ import annotations

import math
import uuid
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QTabletEvent,
)
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from shared.constants import ANNOTATION_COLORS
from shared.widgets.flow_layout import FlowLayout


def render_annotation_op(painter: QPainter, op: dict[str, Any], width: float, height: float) -> None:
    """Render a normalized annotation operation onto any QPainter."""
    tool = op.get("tool", "pen")
    color = QColor(op.get("color", "#EF4444"))
    size = float(op.get("size", 4))
    pts = op.get("points", [])

    if tool == "highlighter":
        color.setAlpha(95)
        size = max(size * 2.5, 12.0)
    elif tool == "eraser":
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        pen = QPen(Qt.GlobalColor.transparent, max(size * 2.5, 14.0), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if len(pts) >= 2:
            path = QPainterPath(QPointF(pts[0][0] * width, pts[0][1] * height))
            for x, y in pts[1:]:
                path.lineTo(x * width, y * height)
            painter.drawPath(path)
        painter.restore()
        return

    pen = QPen(color, size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if tool in ("pen", "highlighter") and pts:
        if len(pts) == 1:
            painter.drawPoint(QPointF(pts[0][0] * width, pts[0][1] * height))
        else:
            path = QPainterPath(QPointF(pts[0][0] * width, pts[0][1] * height))
            for x, y in pts[1:]:
                path.lineTo(x * width, y * height)
            painter.drawPath(path)
        return

    if tool == "text":
        text = str(op.get("text", ""))
        if pts and text:
            p = QPointF(pts[0][0] * width, pts[0][1] * height)
            font = QFont("Segoe UI", max(12, int(size * 3.5)), QFont.Weight.Bold)
            painter.setFont(font)
            # Subtle dark backing for legibility over VS Code
            fm = painter.fontMetrics()
            rect = fm.boundingRect(text).adjusted(-6, -3, 6, 3)
            rect.moveTopLeft(p.toPoint() - QPointF(0, fm.ascent()).toPoint())
            painter.fillRect(rect, QColor(15, 23, 42, 195))
            painter.setPen(color)
            painter.drawText(p, text)
        return

    if len(pts) < 2:
        return

    p1 = QPointF(pts[0][0] * width, pts[0][1] * height)
    p2 = QPointF(pts[-1][0] * width, pts[-1][1] * height)

    if tool == "line":
        painter.drawLine(p1, p2)
    elif tool == "underline":
        painter.drawLine(QPointF(p1.x(), p1.y()), QPointF(p2.x(), p1.y()))
    elif tool == "rect":
        painter.drawRect(QRectF(p1, p2).normalized())
    elif tool == "circle":
        painter.drawEllipse(QRectF(p1, p2).normalized())
    elif tool == "arrow":
        painter.drawLine(p1, p2)
        angle = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
        head_len = max(12.0, size * 3.2)
        a1 = QPointF(p2.x() - head_len * math.cos(angle - math.pi / 6), p2.y() - head_len * math.sin(angle - math.pi / 6))
        a2 = QPointF(p2.x() - head_len * math.cos(angle + math.pi / 6), p2.y() - head_len * math.sin(angle + math.pi / 6))
        painter.drawLine(p2, a1)
        painter.drawLine(p2, a2)


class AnnotationOverlayWidget(QWidget):
    """Transparent overlay widget placed directly above the shared screen pixmap."""

    op_created = Signal(dict)
    op_undone = Signal(str)
    cleared = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)

        self.active = False  # When False, click-through to remote desktop control!
        self.tool = "pen"
        self.color = "#EF4444"
        self.brush_size = 4

        self.ops: list[dict[str, Any]] = []
        self._redo_stack: list[dict[str, Any]] = []
        self._current_op: Optional[dict[str, Any]] = None
        self._drawing = False
        self._update_click_through()

    def _update_click_through(self) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not self.active)
        self.setCursor(Qt.CursorShape.CrossCursor if self.active else Qt.CursorShape.ArrowCursor)
        self.update()

    def set_active(self, active: bool) -> None:
        self.active = active
        self._drawing = False
        self._current_op = None
        self._update_click_through()

    def set_tool(self, tool: str) -> None:
        self.tool = tool

    def set_color(self, color: str) -> None:
        self.color = color

    def set_brush_size(self, size: int) -> None:
        self.brush_size = max(1, min(20, int(size)))

    def _norm_pos(self, pos: QPointF) -> list[float]:
        w = max(1.0, float(self.width()))
        h = max(1.0, float(self.height()))
        return [round(max(0.0, min(1.0, pos.x() / w)), 4), round(max(0.0, min(1.0, pos.y() / h)), 4)]

    def add_remote_op(self, op: dict[str, Any]) -> None:
        self.ops.append(op)
        self.update()

    def remove_remote_op(self, op_id: str = "") -> None:
        if not self.ops:
            return
        if op_id:
            self.ops = [o for o in self.ops if o.get("id") != op_id]
        else:
            self.ops.pop()
        self.update()

    def set_all_ops(self, ops: list[dict[str, Any]]) -> None:
        self.ops = list(ops)
        self.update()

    def undo(self) -> None:
        if not self.ops:
            return
        op = self.ops.pop()
        self._redo_stack.append(op)
        self.op_undone.emit(str(op.get("id", "")))
        self.update()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        op = self._redo_stack.pop()
        self.ops.append(op)
        self.op_created.emit(op)
        self.update()

    def clear_all(self, emit_signal: bool = True) -> None:
        self.ops.clear()
        self._redo_stack.clear()
        self._current_op = None
        if emit_signal:
            self.cleared.emit()
        self.update()

    def paintEvent(self, _event) -> None:
        if not self.ops and not self._current_op:
            return
        layer = QImage(self.size(), QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        for op in self.ops:
            render_annotation_op(lp, op, w, h)
        if self._current_op:
            render_annotation_op(lp, self._current_op, w, h)
        lp.end()

        painter = QPainter(self)
        painter.drawImage(0, 0, layer)
        painter.end()

    def _begin_stroke(self, pos: QPointF) -> None:
        if not self.active:
            return
        if self.tool == "text":
            text, ok = QInputDialog.getText(self, "Add Text Annotation", "Enter explanation text:")
            if ok and text.strip():
                op = {
                    "id": uuid.uuid4().hex[:10],
                    "tool": "text",
                    "color": self.color,
                    "size": self.brush_size,
                    "points": [self._norm_pos(pos)],
                    "text": text.strip(),
                }
                self.ops.append(op)
                self._redo_stack.clear()
                self.op_created.emit(op)
                self.update()
            return
        self._drawing = True
        self._current_op = {
            "id": uuid.uuid4().hex[:10],
            "tool": self.tool,
            "color": self.color,
            "size": self.brush_size,
            "points": [self._norm_pos(pos)],
        }
        self.update()

    def _continue_stroke(self, pos: QPointF) -> None:
        if not self._drawing or not self._current_op:
            return
        pt = self._norm_pos(pos)
        if self.tool in ("pen", "highlighter", "eraser"):
            self._current_op["points"].append(pt)
        else:
            if len(self._current_op["points"]) == 1:
                self._current_op["points"].append(pt)
            else:
                self._current_op["points"][-1] = pt
        self.update()

    def _end_stroke(self) -> None:
        if not self._drawing or not self._current_op:
            return
        self._drawing = False
        op = self._current_op
        self._current_op = None
        self.ops.append(op)
        self._redo_stack.clear()
        self.op_created.emit(op)
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_stroke(event.position())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drawing:
            self._continue_stroke(event.position())
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drawing:
            self._end_stroke()
            event.accept()

    def tabletEvent(self, event: QTabletEvent) -> None:
        if not self.active:
            event.ignore()
            return
        etype = event.type()
        if etype == QTabletEvent.Type.TabletPress:
            self._begin_stroke(event.position())
        elif etype == QTabletEvent.Type.TabletMove:
            self._continue_stroke(event.position())
        elif etype == QTabletEvent.Type.TabletRelease:
            self._end_stroke()
        event.accept()

    def render_composite(self, background: Optional[QPixmap] = None) -> QPixmap:
        w = background.width() if background and not background.isNull() else max(1, self.width())
        h = background.height() if background and not background.isNull() else max(1, self.height())
        out = QPixmap(w, h)
        out.fill(QColor("#0F172A"))
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if background and not background.isNull():
            p.drawPixmap(0, 0, background)
        layer = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        lp = QPainter(layer)
        lp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for op in self.ops:
            render_annotation_op(lp, op, float(w), float(h))
        lp.end()
        p.drawImage(0, 0, layer)
        p.end()
        return out

    def export_png(self, background: Optional[QPixmap] = None) -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(self, "Export Annotations as PNG", "annotations.png", "PNG Images (*.png)")
        if not path:
            return None
        self.render_composite(background).save(path, "PNG")
        return path

    def export_pdf(self, background: Optional[QPixmap] = None) -> Optional[str]:
        path, _ = QFileDialog.getSaveFileName(self, "Export Annotations as PDF", "annotations.pdf", "PDF Files (*.pdf)")
        if not path:
            return None
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(path)
        pm = self.render_composite(background)
        painter = QPainter(printer)
        rect = painter.viewport()
        scaled = pm.scaled(rect.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        painter.drawPixmap(0, 0, scaled)
        painter.end()
        return path


class AnnotationToolbar(QWidget):
    """Compact floating/docked toolbar controlling AnnotationOverlayWidget."""

    mode_toggled = Signal(bool)
    export_png_requested = Signal()
    export_pdf_requested = Signal()

    def __init__(self, overlay: AnnotationOverlayWidget, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.overlay = overlay
        self.setObjectName("SurfaceAlt")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)

        row1 = FlowLayout(h_spacing=5, v_spacing=5)

        self.toggle_btn = QPushButton("Annotate: OFF")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setProperty("variant", "tool")
        self.toggle_btn.setToolTip("Toggle between drawing annotations and normal remote mouse control")
        self.toggle_btn.toggled.connect(self._on_toggle)
        row1.addWidget(self.toggle_btn)

        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        tools = [
            ("pen", "Pen"),
            ("highlighter", "Highlight"),
            ("eraser", "Erase"),
            ("arrow", "Arrow"),
            ("line", "Line"),
            ("rect", "Rect"),
            ("circle", "Circle"),
            ("underline", "Under"),
            ("text", "Text"),
        ]
        for key, label in tools:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("variant", "tool")
            btn.setToolTip(key.capitalize())
            if key == "pen":
                btn.setChecked(True)
            btn.clicked.connect(lambda _c, k=key: self.overlay.set_tool(k))
            self.tool_group.addButton(btn)
            row1.addWidget(btn)
        layout.addLayout(row1)

        row2 = FlowLayout(h_spacing=5, v_spacing=5)

        # Quick color swatches
        for hex_col, name in ANNOTATION_COLORS[:5]:
            cbtn = QPushButton()
            cbtn.setFixedSize(20, 20)
            cbtn.setToolTip(name)
            cbtn.setStyleSheet(f"background:{hex_col}; border:2px solid #475569; border-radius:10px; padding:0;")
            cbtn.clicked.connect(lambda _c, col=hex_col: self.overlay.set_color(col))
            row2.addWidget(cbtn)

        custom_col_btn = QPushButton("Color")
        custom_col_btn.setProperty("variant", "tool")
        custom_col_btn.clicked.connect(self._pick_color)
        row2.addWidget(custom_col_btn)

        size_lbl = QLabel("4px")
        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(1, 20)
        self.size_slider.setValue(4)
        self.size_slider.setFixedWidth(80)
        self.size_slider.valueChanged.connect(lambda v: (self.overlay.set_brush_size(v), size_lbl.setText(f"{v}px")))
        row2.addWidget(self.size_slider)
        row2.addWidget(size_lbl)

        undo_btn = QPushButton("Undo")
        undo_btn.clicked.connect(self.overlay.undo)
        redo_btn = QPushButton("Redo")
        redo_btn.clicked.connect(self.overlay.redo)
        clr_btn = QPushButton("Clear")
        clr_btn.clicked.connect(lambda: self.overlay.clear_all(True))
        png_btn = QPushButton("PNG")
        png_btn.clicked.connect(self.export_png_requested.emit)
        pdf_btn = QPushButton("PDF")
        pdf_btn.clicked.connect(self.export_pdf_requested.emit)

        for b in (undo_btn, redo_btn, clr_btn, png_btn, pdf_btn):
            b.setProperty("variant", "tool")
            row2.addWidget(b)
        layout.addLayout(row2)

    def _on_toggle(self, checked: bool) -> None:
        self.overlay.set_active(checked)
        self.toggle_btn.setText("Annotate: ON" if checked else "Annotate: OFF")
        self.mode_toggled.emit(checked)

    def _pick_color(self) -> None:
        col = QColorDialog.getColor(QColor(self.overlay.color), self, "Select Annotation Color")
        if col.isValid():
            self.overlay.set_color(col.name())
