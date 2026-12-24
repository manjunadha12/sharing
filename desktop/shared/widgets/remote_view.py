"""Interactive Remote Screen Viewer with embedded transparent Digital Pen Annotation Overlay."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from shared.config import get_local_snapshots_dir
from shared.widgets.annotation_overlay import AnnotationOverlayWidget, AnnotationToolbar
from shared.widgets.flow_layout import FlowLayout

_QT_KEY_NAMES = {
    Qt.Key.Key_Return: "Return",
    Qt.Key.Key_Enter: "Enter",
    Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Tab: "Tab",
    Qt.Key.Key_Space: "Space",
    Qt.Key.Key_Escape: "Escape",
    Qt.Key.Key_Delete: "Delete",
    Qt.Key.Key_Home: "Home",
    Qt.Key.Key_End: "End",
    Qt.Key.Key_PageUp: "PageUp",
    Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Left: "Left",
    Qt.Key.Key_Right: "Right",
    Qt.Key.Key_Up: "Up",
    Qt.Key.Key_Down: "Down",
    Qt.Key.Key_F1: "F1",
    Qt.Key.Key_F2: "F2",
    Qt.Key.Key_F3: "F3",
    Qt.Key.Key_F4: "F4",
    Qt.Key.Key_F5: "F5",
    Qt.Key.Key_F6: "F6",
    Qt.Key.Key_F7: "F7",
    Qt.Key.Key_F8: "F8",
    Qt.Key.Key_F9: "F9",
    Qt.Key.Key_F10: "F10",
    Qt.Key.Key_F11: "F11",
    Qt.Key.Key_F12: "F12",
}


class ScreenCanvas(QWidget):
    """Renders incoming student screen frames with aspect ratio fit and forwards authorized input."""

    input_event = Signal(dict)

    def __init__(self, interactive: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.interactive = interactive
        self.control_enabled = False
        self.paused = False
        self.monitor_index = 1
        self._pixmap: Optional[QPixmap] = None
        self._draw_rect = QRectF()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 240)

        self.overlay = AnnotationOverlayWidget(self)

    def set_frame(self, pixmap: QPixmap) -> None:
        if self.paused:
            return
        self._pixmap = pixmap
        self.update()

    def current_pixmap(self) -> Optional[QPixmap]:
        return self._pixmap

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._recalc_rect()

    def _recalc_rect(self) -> None:
        if self._pixmap and not self._pixmap.isNull():
            pw, ph = self._pixmap.width(), self._pixmap.height()
            ww, wh = self.width(), self.height()
            scale = min(ww / max(1, pw), wh / max(1, ph))
            dw, dh = pw * scale, ph * scale
            self._draw_rect = QRectF((ww - dw) / 2, (wh - dh) / 2, dw, dh)
        else:
            self._draw_rect = QRectF(0, 0, self.width(), self.height())
        self.overlay.setGeometry(self._draw_rect.toRect())

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#20222C"))
        if self._pixmap and not self._pixmap.isNull():
            self._recalc_rect()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(self._draw_rect, self._pixmap, QRectF(self._pixmap.rect()))
        else:
            painter.setPen(QColor("#CFD7ED"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "No live screen is being captured.\nWaiting for student consent to share their screen.",
            )
        painter.end()

    def _to_norm(self, pos: QPointF) -> Optional[tuple[float, float]]:
        if self._draw_rect.width() <= 1 or self._draw_rect.height() <= 1:
            return None
        nx = (pos.x() - self._draw_rect.left()) / self._draw_rect.width()
        ny = (pos.y() - self._draw_rect.top()) / self._draw_rect.height()
        if 0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0:
            return round(nx, 4), round(ny, 4)
        return None

    def _can_send_input(self) -> bool:
        return self.interactive and self.control_enabled and not self.paused and not self.overlay.active

    def mouseMoveEvent(self, event) -> None:
        if not self._can_send_input():
            return
        pt = self._to_norm(event.position())
        if pt:
            self.input_event.emit({"type": "input_event", "action": "move", "x": pt[0], "y": pt[1], "monitor": self.monitor_index})

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        if not self._can_send_input():
            return
        pt = self._to_norm(event.position())
        if not pt:
            return
        btn = "right" if event.button() == Qt.MouseButton.RightButton else ("middle" if event.button() == Qt.MouseButton.MiddleButton else "left")
        self.input_event.emit({"type": "input_event", "action": "press", "button": btn, "x": pt[0], "y": pt[1], "monitor": self.monitor_index})

    def mouseReleaseEvent(self, event) -> None:
        if not self._can_send_input():
            return
        pt = self._to_norm(event.position())
        if not pt:
            return
        btn = "right" if event.button() == Qt.MouseButton.RightButton else ("middle" if event.button() == Qt.MouseButton.MiddleButton else "left")
        self.input_event.emit({"type": "input_event", "action": "release", "button": btn, "x": pt[0], "y": pt[1], "monitor": self.monitor_index})

    def mouseDoubleClickEvent(self, event) -> None:
        if not self._can_send_input():
            return
        pt = self._to_norm(event.position())
        if pt:
            self.input_event.emit({"type": "input_event", "action": "click", "button": "left", "count": 2, "x": pt[0], "y": pt[1], "monitor": self.monitor_index})

    def wheelEvent(self, event) -> None:
        if not self._can_send_input():
            return
        dy = event.angleDelta().y() / 120.0
        dx = event.angleDelta().x() / 120.0
        self.input_event.emit({"type": "input_event", "action": "scroll", "dx": round(dx, 2), "dy": round(dy, 2), "monitor": self.monitor_index})

    def keyPressEvent(self, event) -> None:
        if not self._can_send_input():
            super().keyPressEvent(event)
            return
        mods = []
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            mods.append("Control")
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            mods.append("Shift")
        if event.modifiers() & Qt.KeyboardModifier.AltModifier:
            mods.append("Alt")
        key_name = _QT_KEY_NAMES.get(event.key(), "")
        text = event.text()
        if key_name:
            self.input_event.emit({"type": "input_event", "action": "key_press", "key": key_name, "modifiers": mods})
        elif text and not mods:
            self.input_event.emit({"type": "input_event", "action": "text", "text": text})
        elif text and mods:
            self.input_event.emit({"type": "input_event", "action": "key_press", "key": text.lower(), "modifiers": mods})
        event.accept()


class RemoteScreenPanel(QWidget):
    input_event = Signal(dict)
    annotation_op = Signal(dict)
    annotation_undo = Signal(str)
    annotation_clear = Signal()
    annotation_mode_changed = Signal(bool)
    screen_config_requested = Signal(dict)
    screenshot_captured = Signal(str, bytes)  # filename, jpeg_bytes

    def __init__(self, interactive: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._is_fullscreen = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Control toolbar card (2 compact rows to prevent button clipping)
        ctrl = QFrame()
        ctrl.setObjectName("card")
        cv = QVBoxLayout(ctrl)
        cv.setContentsMargins(12, 8, 12, 8)
        cv.setSpacing(6)

        row1 = FlowLayout(h_spacing=8, v_spacing=6)
        self.status_badge = QLabel("Screen: Waiting")
        self.status_badge.setProperty("role", "offline")
        row1.addWidget(self.status_badge)

        self.control_badge = QLabel("Control: Off")
        self.control_badge.setProperty("role", "offline")
        row1.addWidget(self.control_badge)

        row1.addWidget(QLabel("Monitor:"))
        self.monitor_box = QComboBox()
        self.monitor_box.addItem("Display 1", 1)
        self.monitor_box.currentIndexChanged.connect(self._on_monitor_changed)
        row1.addWidget(self.monitor_box)

        self.quality_box = QComboBox()
        self.quality_box.addItem("Quality: High", (12, 1600, 75))
        self.quality_box.addItem("Quality: Balanced", (8, 1280, 62))
        self.quality_box.addItem("Quality: Low BW", (5, 960, 48))
        self.quality_box.setCurrentIndex(1)
        self.quality_box.currentIndexChanged.connect(self._on_quality_changed)
        row1.addWidget(self.quality_box)

        self.quality_lbl = QLabel("-- ms")
        self.quality_lbl.setObjectName("Muted")
        row1.addWidget(self.quality_lbl)
        cv.addLayout(row1)

        row2 = FlowLayout(h_spacing=8, v_spacing=6)
        self.pause_btn = QPushButton("Pause View")
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._on_pause)
        row2.addWidget(self.pause_btn)

        if interactive:
            vscode_btn = QPushButton("Open VS Code")
            vscode_btn.setToolTip("Launch VS Code on student's laptop (requires remote control permission)")
            vscode_btn.clicked.connect(lambda: self.input_event.emit({"type": "input_event", "action": "open_vscode"}))
            row2.addWidget(vscode_btn)

            paste_btn = QPushButton("Send Text/Clip")
            paste_btn.clicked.connect(self._send_clipboard)
            row2.addWidget(paste_btn)

        shot_btn = QPushButton("Screenshot")
        shot_btn.clicked.connect(self.capture_screenshot)
        row2.addWidget(shot_btn)

        fs_btn = QPushButton("Fullscreen")
        fs_btn.clicked.connect(self._toggle_fullscreen)
        row2.addWidget(fs_btn)
        cv.addLayout(row2)
        layout.addWidget(ctrl)

        self.canvas = ScreenCanvas(interactive=interactive)
        self.canvas.input_event.connect(self.input_event.emit)
        self.canvas.overlay.op_created.connect(self.annotation_op.emit)
        self.canvas.overlay.op_undone.connect(self.annotation_undo.emit)
        self.canvas.overlay.cleared.connect(self.annotation_clear.emit)

        # Annotation toolbar right below controls
        self.ann_toolbar = AnnotationToolbar(self.canvas.overlay)
        self.ann_toolbar.mode_toggled.connect(self.annotation_mode_changed.emit)
        self.ann_toolbar.export_png_requested.connect(lambda: self.canvas.overlay.export_png(self.canvas.current_pixmap()))
        self.ann_toolbar.export_pdf_requested.connect(lambda: self.canvas.overlay.export_pdf(self.canvas.current_pixmap()))
        ann_scroll = QFrame()
        ann_scroll.setObjectName("card")
        al = QHBoxLayout(ann_scroll)
        al.setContentsMargins(6, 6, 6, 6)
        al.addWidget(self.ann_toolbar)
        layout.addWidget(ann_scroll)
        layout.addWidget(self.canvas, 1)

    def set_permissions(self, screen_allowed: bool, control_allowed: bool, paused: bool) -> None:
        if screen_allowed:
            self.status_badge.setText("Viewing screen")
            self.status_badge.setProperty("role", "live")
        else:
            self.status_badge.setText("Screen: Off")
            self.status_badge.setProperty("role", "offline")
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)

        active_ctrl = control_allowed and not paused
        self.canvas.control_enabled = active_ctrl
        if active_ctrl:
            self.control_badge.setText("Control: Active")
            self.control_badge.setProperty("role", "live")
        elif paused and control_allowed:
            self.control_badge.setText("Control: Paused")
            self.control_badge.setProperty("role", "dangerPill")
        else:
            self.control_badge.setText("Control: View only")
            self.control_badge.setProperty("role", "offline")
        self.control_badge.style().unpolish(self.control_badge)
        self.control_badge.style().polish(self.control_badge)

    def update_monitors(self, monitors: list[dict]) -> None:
        self.monitor_box.blockSignals(True)
        self.monitor_box.clear()
        for m in monitors:
            self.monitor_box.addItem(m.get("name", f"Display {m.get('index', 1)}"), m.get("index", 1))
        self.monitor_box.blockSignals(False)

    def display_frame_message(self, msg: dict) -> None:
        data_b64 = msg.get("data", "")
        if not data_b64:
            return
        try:
            raw = base64.b64decode(data_b64.encode("ascii"))
            img = QImage.fromData(raw, "JPEG")
            if not img.isNull():
                self.canvas.set_frame(QPixmap.fromImage(img))
        except Exception:
            pass

    def _on_monitor_changed(self) -> None:
        idx = self.monitor_box.currentData() or 1
        self.canvas.monitor_index = int(idx)
        self.screen_config_requested.emit({"type": "screen_config", "monitor_index": int(idx)})

    def _on_quality_changed(self) -> None:
        val = self.quality_box.currentData()
        if val:
            fps, mw, q = val
            self.screen_config_requested.emit({"type": "screen_config", "fps": fps, "max_width": mw, "quality": q})

    def _on_pause(self, checked: bool) -> None:
        self.canvas.paused = checked
        self.pause_btn.setText("Resume View" if checked else "Pause View")

    def _send_clipboard(self) -> None:
        txt, ok = QInputDialog.getMultiLineText(self, "Paste to Student", "Text to paste at remote cursor:")
        if ok and txt:
            self.input_event.emit({"type": "input_event", "action": "clipboard_paste", "text": txt})

    def capture_screenshot(self) -> None:
        comp = self.canvas.overlay.render_composite(self.canvas.current_pixmap())
        default_dir = get_local_snapshots_dir()
        path, _ = QFileDialog.getSaveFileName(self, "Save Screenshot", str(default_dir / "lesson_screenshot.png"), "PNG Images (*.png)")
        if path:
            comp.save(path, "PNG")
            QMessageBox.information(self, "Saved", f"Screenshot saved to:\n{path}")

    def _toggle_fullscreen(self) -> None:
        win = self.window()
        if win.isFullScreen():
            win.showNormal()
        else:
            win.showFullScreen()

    def set_latency(self, ms: int) -> None:
        color = "#22C55E" if ms < 120 else ("#F59E0B" if ms < 300 else "#EF4444")
        self.quality_lbl.setText(f"{ms} ms")
        self.quality_lbl.setStyleSheet(f"color:{color}; font-weight:600;")
