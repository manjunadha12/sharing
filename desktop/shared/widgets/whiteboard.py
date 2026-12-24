"""Zoomable, pannable Digital Whiteboard with live collaboration and PNG/PDF/JSON export."""

from __future__ import annotations

import json
import math
import uuid
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QFileDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsLineItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsEllipseItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from shared.constants import ANNOTATION_COLORS
from shared.widgets.flow_layout import FlowLayout


class WhiteboardCanvas(QGraphicsView):
    op_created = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self._scene.setSceneRect(-2000, -1500, 4000, 3000)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setBackgroundBrush(QBrush(QColor("#FFFFFF")))
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

        self.tool = "pen"
        self.color = "#5545E8"
        self.brush_size = 4
        self.can_draw = True

        self._drawing = False
        self._panning = False
        self._last_pan = QPointF()
        self._start_pt = QPointF()
        self._current_pts: list[list[float]] = []
        self._temp_item: Optional[QGraphicsItem] = None

        self.ops: list[dict[str, Any]] = []
        self._op_items: dict[str, list[QGraphicsItem]] = {}
        self._redo_ops: list[dict[str, Any]] = []

    def draw_grid_background(self, light_board: bool = False) -> None:
        bg = QColor("#FFFFFF") if light_board else QColor("#0F172A")
        self.setBackgroundBrush(QBrush(bg))

    def _build_items_for_op(self, op: dict[str, Any]) -> list[QGraphicsItem]:
        tool = op.get("tool", "pen")
        color = QColor(op.get("color", "#3B82F6"))
        size = float(op.get("size", 4))
        pts = op.get("points", [])
        items: list[QGraphicsItem] = []

        if tool == "highlighter":
            color.setAlpha(90)
            size = max(14.0, size * 2.5)
        elif tool == "eraser":
            bg = self.backgroundBrush().color()
            color = bg
            size = max(16.0, size * 3.0)

        pen = QPen(color, size, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)

        if tool in ("pen", "highlighter", "eraser") and pts:
            path = QPainterPath(QPointF(pts[0][0], pts[0][1]))
            for x, y in pts[1:]:
                path.lineTo(x, y)
            item = QGraphicsPathItem(path)
            item.setPen(pen)
            self._scene.addItem(item)
            items.append(item)
        elif tool == "line" and len(pts) >= 2:
            item = QGraphicsLineItem(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1])
            item.setPen(pen)
            self._scene.addItem(item)
            items.append(item)
        elif tool == "rect" and len(pts) >= 2:
            r = QRectF(QPointF(*pts[0]), QPointF(*pts[-1])).normalized()
            item = QGraphicsRectItem(r)
            item.setPen(pen)
            self._scene.addItem(item)
            items.append(item)
        elif tool == "circle" and len(pts) >= 2:
            r = QRectF(QPointF(*pts[0]), QPointF(*pts[-1])).normalized()
            item = QGraphicsEllipseItem(r)
            item.setPen(pen)
            self._scene.addItem(item)
            items.append(item)
        elif tool == "arrow" and len(pts) >= 2:
            p1, p2 = QPointF(*pts[0]), QPointF(*pts[-1])
            path = QPainterPath(p1)
            path.lineTo(p2)
            angle = math.atan2(p2.y() - p1.y(), p2.x() - p1.x())
            hlen = max(12.0, size * 3.0)
            path.moveTo(p2)
            path.lineTo(p2.x() - hlen * math.cos(angle - math.pi / 6), p2.y() - hlen * math.sin(angle - math.pi / 6))
            path.moveTo(p2)
            path.lineTo(p2.x() - hlen * math.cos(angle + math.pi / 6), p2.y() - hlen * math.sin(angle + math.pi / 6))
            item = QGraphicsPathItem(path)
            item.setPen(pen)
            self._scene.addItem(item)
            items.append(item)
        elif tool == "text" and pts and op.get("text"):
            item = QGraphicsTextItem(str(op["text"]))
            item.setDefaultTextColor(color)
            item.setFont(QFont("Segoe UI", max(12, int(size * 3))))
            item.setPos(pts[0][0], pts[0][1])
            self._scene.addItem(item)
            items.append(item)
        return items

    def add_op(self, op: dict[str, Any], emit_signal: bool = False) -> None:
        oid = str(op.get("id") or uuid.uuid4().hex[:10])
        op["id"] = oid
        self.ops.append(op)
        self._op_items[oid] = self._build_items_for_op(op)
        if emit_signal:
            self._redo_ops.clear()
            self.op_created.emit(op)

    def remove_op(self, op_id: str = "") -> Optional[str]:
        if not self.ops:
            return None
        target = None
        if op_id:
            for i in range(len(self.ops) - 1, -1, -1):
                if self.ops[i].get("id") == op_id:
                    target = self.ops.pop(i)
                    break
        else:
            target = self.ops.pop()
        if target:
            oid = target["id"]
            for it in self._op_items.pop(oid, []):
                self._scene.removeItem(it)
            return oid
        return None

    def clear_board(self) -> None:
        self._scene.clear()
        self.ops.clear()
        self._op_items.clear()
        self._redo_ops.clear()

    def load_ops(self, ops: list[dict[str, Any]]) -> None:
        self.clear_board()
        for op in ops:
            self.add_op(op, emit_signal=False)

    def mousePressEvent(self, event) -> None:
        if self.tool == "pan" or event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._last_pan = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if not self.can_draw:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            sp = self.mapToScene(event.position().toPoint())
            if self.tool == "text":
                txt, ok = QInputDialog.getText(self, "Whiteboard Text", "Enter text:")
                if ok and txt.strip():
                    self.add_op(
                        {"tool": "text", "color": self.color, "size": self.brush_size, "points": [[sp.x(), sp.y()]], "text": txt.strip()},
                        emit_signal=True,
                    )
                return
            self._drawing = True
            self._start_pt = sp
            self._current_pts = [[round(sp.x(), 1), round(sp.y(), 1)]]
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            delta = event.position() - self._last_pan
            self._last_pan = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return
        if not self._drawing:
            return
        sp = self.mapToScene(event.position().toPoint())
        if self.tool in ("pen", "highlighter", "eraser"):
            self._current_pts.append([round(sp.x(), 1), round(sp.y(), 1)])
        else:
            self._current_pts = [[round(self._start_pt.x(), 1), round(self._start_pt.y(), 1)], [round(sp.x(), 1), round(sp.y(), 1)]]
        # Render temporary preview
        if self._temp_item is not None:
            self._scene.removeItem(self._temp_item)
            self._temp_item = None
        preview_op = {"tool": self.tool, "color": self.color, "size": self.brush_size, "points": self._current_pts}
        built = self._build_items_for_op(preview_op)
        self._temp_item = built[0] if built else None
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._panning:
            self._panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return
        if self._drawing:
            self._drawing = False
            if self._temp_item is not None:
                self._scene.removeItem(self._temp_item)
                self._temp_item = None
            if self._current_pts:
                op = {
                    "id": uuid.uuid4().hex[:10],
                    "tool": self.tool,
                    "color": self.color,
                    "size": self.brush_size,
                    "points": self._current_pts,
                }
                self.add_op(op, emit_signal=True)
            self._current_pts = []
            event.accept()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            self.scale(factor, factor)
            event.accept()
            return
        super().wheelEvent(event)


class WhiteboardWidget(QWidget):
    op_created = Signal(dict)
    op_undone = Signal(str)
    board_cleared = Signal()
    student_draw_toggled = Signal(bool)
    snapshot_saved = Signal(str, str)  # title, json_data

    def __init__(self, is_teacher: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.is_teacher = is_teacher
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        hdr = QVBoxLayout()
        hdr.setSpacing(2)
        wt = QLabel("Whiteboard")
        wt.setProperty("role", "title")
        ws = QLabel("Draw, explain, and collaborate on a shared canvas.")
        ws.setProperty("role", "subhead")
        hdr.addWidget(wt)
        hdr.addWidget(ws)
        layout.addLayout(hdr)

        bar = QFrame()
        bar.setObjectName("card")
        bv = QVBoxLayout(bar)
        bv.setContentsMargins(12, 8, 12, 8)
        bv.setSpacing(6)

        row1 = FlowLayout(h_spacing=6, v_spacing=6)

        self.canvas = WhiteboardCanvas()
        self.canvas.op_created.connect(self.op_created.emit)

        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for key, lbl in [
            ("pen", "Pen"),
            ("highlighter", "Highlight"),
            ("eraser", "Eraser"),
            ("line", "Line"),
            ("arrow", "Arrow"),
            ("rect", "Rect"),
            ("circle", "Circle"),
            ("text", "Text"),
            ("pan", "Pan"),
        ]:
            btn = QPushButton(lbl)
            btn.setCheckable(True)
            btn.setProperty("variant", "tool")
            if key == "pen":
                btn.setChecked(True)
            btn.clicked.connect(lambda _c, k=key: setattr(self.canvas, "tool", k))
            grp.addButton(btn)
            row1.addWidget(btn)

        self.bg_toggle = QCheckBox("White BG")
        self.bg_toggle.setChecked(True)
        self.bg_toggle.toggled.connect(self.canvas.draw_grid_background)
        row1.addWidget(self.bg_toggle)

        if is_teacher:
            self.perm_cb = QCheckBox("Student draw")
            self.perm_cb.setToolTip("Allow student to draw on the shared whiteboard")
            self.perm_cb.setChecked(True)
            self.perm_cb.toggled.connect(self.student_draw_toggled.emit)
            row1.addWidget(self.perm_cb)
        else:
            self.perm_lbl = QLabel("Drawing: Enabled")
            self.perm_lbl.setObjectName("Muted")
            row1.addWidget(self.perm_lbl)
        bv.addLayout(row1)

        row2 = FlowLayout(h_spacing=6, v_spacing=6)
        for hex_col, name in ANNOTATION_COLORS[:5]:
            cb = QPushButton()
            cb.setFixedSize(20, 20)
            cb.setToolTip(name)
            cb.setStyleSheet(f"background:{hex_col}; border:2px solid #475569; border-radius:10px; padding:0;")
            cb.clicked.connect(lambda _c, c=hex_col: setattr(self.canvas, "color", c))
            row2.addWidget(cb)

        col_btn = QPushButton("Color")
        col_btn.setProperty("variant", "tool")
        col_btn.clicked.connect(self._pick_color)
        row2.addWidget(col_btn)

        self.size_slider = QSlider(Qt.Orientation.Horizontal)
        self.size_slider.setRange(1, 20)
        self.size_slider.setValue(4)
        self.size_slider.setFixedWidth(75)
        self.size_slider.valueChanged.connect(lambda v: setattr(self.canvas, "brush_size", v))
        row2.addWidget(self.size_slider)

        for lbl, fn in [
            ("Undo", self.undo),
            ("Redo", self.redo),
            ("+", lambda: self.canvas.scale(1.2, 1.2)),
            ("-", lambda: self.canvas.scale(1 / 1.2, 1 / 1.2)),
            ("Reset", lambda: self.canvas.resetTransform()),
            ("Clear", self._clear_clicked),
            ("Save", self.save_board_json),
            ("PNG", self.export_png),
            ("PDF", self.export_pdf),
        ]:
            b = QPushButton(lbl)
            b.setProperty("variant", "tool")
            b.clicked.connect(fn)
            row2.addWidget(b)

        bv.addLayout(row2)
        layout.addWidget(bar)
        layout.addWidget(self.canvas, 1)

    def set_student_can_draw(self, allowed: bool) -> None:
        if not self.is_teacher:
            self.canvas.can_draw = allowed
            self.perm_lbl.setText("Drawing: Enabled" if allowed else "Drawing: View Only")

    def _pick_color(self) -> None:
        c = QColorDialog.getColor(QColor(self.canvas.color), self, "Whiteboard Color")
        if c.isValid():
            self.canvas.color = c.name()

    def undo(self) -> None:
        if not self.canvas.ops:
            return
        last = self.canvas.ops[-1]
        self.canvas._redo_ops.append(last)
        oid = self.canvas.remove_op(last["id"])
        if oid:
            self.op_undone.emit(oid)

    def redo(self) -> None:
        if not self.canvas._redo_ops:
            return
        op = self.canvas._redo_ops.pop()
        self.canvas.add_op(op, emit_signal=True)

    def _clear_clicked(self) -> None:
        self.canvas.clear_board()
        self.board_cleared.emit()

    def _render_scene_pixmap(self) -> QPixmap:
        rect = self.canvas._scene.itemsBoundingRect().adjusted(-40, -40, 40, 40)
        if rect.isEmpty():
            rect = QRectF(0, 0, 1280, 720)
        pm = QPixmap(int(max(600, rect.width())), int(max(400, rect.height())))
        pm.fill(self.canvas.backgroundBrush().color())
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.canvas._scene.render(p, QRectF(pm.rect()), rect)
        p.end()
        return pm

    def save_board_json(self) -> None:
        data = json.dumps(self.canvas.ops, indent=2)
        path, _ = QFileDialog.getSaveFileName(self, "Save Whiteboard", "whiteboard.json", "Whiteboard JSON (*.json)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            self.snapshot_saved.emit("Whiteboard Snapshot", data)
            QMessageBox.information(self, "Saved", f"Whiteboard saved to:\n{path}")

    def export_png(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Whiteboard PNG", "whiteboard.png", "PNG Image (*.png)")
        if path:
            self._render_scene_pixmap().save(path, "PNG")
            QMessageBox.information(self, "Exported", f"Whiteboard exported to:\n{path}")

    def export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Whiteboard PDF", "whiteboard.pdf", "PDF File (*.pdf)")
        if path:
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
            pm = self._render_scene_pixmap()
            painter = QPainter(printer)
            vr = painter.viewport()
            scaled = pm.scaled(vr.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            painter.drawPixmap(0, 0, scaled)
            painter.end()
            QMessageBox.information(self, "Exported", f"Whiteboard exported to:\n{path}")
