"""Interactive Remote Screen Viewer with edge-to-edge Fullscreen & Digital Pen Overlay."""

from __future__ import annotations

import base64
import time
from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPixmap, QShortcut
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
    """Renders incoming student screen frames smoothly without recursive paint/resize loops."""

    input_event = Signal(dict)

    def __init__(self, interactive: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.interactive = interactive
        self.control_enabled = False
        self.paused = False
        self.fill_mode = False  # False = aspect fit, True = edge-to-edge fill
        self.monitor_index = 1
        self._pixmap: Optional[QPixmap] = None
        self._last_pm_size: tuple[int, int] = (0, 0)
        self._draw_rect = QRectF()
        self._last_move_sent = 0.0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(360, 240)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

        self.overlay = AnnotationOverlayWidget(self)

    def set_fill_mode(self, fill: bool) -> None:
        self.fill_mode = bool(fill)
        self._recalc_rect()
        self.update()

    def set_frame(self, pixmap: QPixmap) -> None:
        if self.paused or pixmap.isNull():
            return
        self._pixmap = pixmap
        new_sz = (pixmap.width(), pixmap.height())
        # Only recalculate overlay geometry when frame resolution actually changes
        if new_sz != self._last_pm_size:
            self._last_pm_size = new_sz
            self._recalc_rect()
        self.update()

    def current_pixmap(self) -> Optional[QPixmap]:
        return self._pixmap

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._recalc_rect()

    def _recalc_rect(self) -> None:
        ww, wh = self.width(), self.height()
        if self._pixmap and not self._pixmap.isNull() and not self.fill_mode:
            pw, ph = self._pixmap.width(), self._pixmap.height()
            scale = min(ww / max(1, pw), wh / max(1, ph))
            dw, dh = pw * scale, ph * scale
            self._draw_rect = QRectF((ww - dw) / 2, (wh - dh) / 2, dw, dh)
        else:
            self._draw_rect = QRectF(0, 0, ww, wh)
        target = self._draw_rect.toRect()
        if self.overlay.geometry() != target:
            self.overlay.setGeometry(target)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#111318"))
        if self._pixmap and not self._pixmap.isNull():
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
        # Throttle mouse move packets to ~30 Hz so remote cursor feels snappy without flooding WS
        now = time.monotonic()
        if now - self._last_move_sent < 0.033:
            return
        pt = self._to_norm(event.position())
        if pt:
            self._last_move_sent = now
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


class _FullscreenHost(QWidget):
    """Dedicated edge-to-edge frameless fullscreen window with slim floating controls."""

    exit_requested = Signal()

    def __init__(self, interactive: bool = True) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("Remote Screen — Fullscreen")
        self.setStyleSheet("background:#111318;")

        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(0, 0, 0, 0)
        self.root.setSpacing(0)

        self.bar = QFrame(self)
        self.bar.setStyleSheet(
            "QFrame { background:rgba(17,19,24,0.88); border-bottom:1px solid rgba(255,255,255,0.12); }"
            "QPushButton { background:rgba(255,255,255,0.10); color:#F8FAFC; border:1px solid rgba(255,255,255,0.18);"
            " border-radius:7px; padding:5px 12px; font-weight:600; font-size:12px; }"
            "QPushButton:hover { background:rgba(255,255,255,0.20); }"
            "QPushButton:checked { background:#5545E8; border-color:#5545E8; }"
        )
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(12, 6, 12, 6)
        bl.setSpacing(8)

        lbl = QLabel("Live Fullscreen")
        lbl.setStyleSheet("color:#4ADE80; font-weight:700; font-size:12px; background:transparent; border:none;")
        bl.addWidget(lbl)
        bl.addStretch()

        self.fill_btn = QPushButton("Fill Screen")
        self.fill_btn.setCheckable(True)
        bl.addWidget(self.fill_btn)

        self.quality_box = QComboBox()
        self.quality_box.setStyleSheet(
            "QComboBox { background:rgba(255,255,255,0.12); color:#F8FAFC; border:1px solid rgba(255,255,255,0.20);"
            " border-radius:7px; padding:4px 10px; font-weight:600; font-size:12px; }"
            "QComboBox QAbstractItemView { background:#181B29; color:#F8FAFC; selection-background-color:#5545E8; }"
        )
        self.quality_box.addItem("Sharp 1080p", (12, 1920, 76))
        self.quality_box.addItem("Balanced HD", (12, 1600, 72))
        self.quality_box.addItem("Fast", (15, 1280, 64))
        self.quality_box.setCurrentIndex(1)
        bl.addWidget(self.quality_box)

        self.ann_btn = QPushButton("Annotate")
        self.ann_btn.setCheckable(True)
        bl.addWidget(self.ann_btn)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCheckable(True)
        bl.addWidget(self.pause_btn)

        if interactive:
            self.vscode_btn = QPushButton("Open VS Code")
            bl.addWidget(self.vscode_btn)
        else:
            self.vscode_btn = None

        self.shot_btn = QPushButton("Screenshot")
        bl.addWidget(self.shot_btn)

        exit_btn = QPushButton("Exit Fullscreen (Esc)")
        exit_btn.setStyleSheet("background:#EF4444; border-color:#EF4444; color:#FFFFFF;")
        exit_btn.clicked.connect(self.exit_requested.emit)
        bl.addWidget(exit_btn)

        self.root.addWidget(self.bar)
        self.esc_sc = QShortcut(QKeySequence("Escape"), self)
        self.esc_sc.activated.connect(self.exit_requested.emit)
        self.f11_sc = QShortcut(QKeySequence("F11"), self)
        self.f11_sc.activated.connect(self.exit_requested.emit)


class RemoteScreenPanel(QWidget):
    input_event = Signal(dict)
    annotation_op = Signal(dict)
    annotation_undo = Signal(str)
    annotation_clear = Signal()
    annotation_mode_changed = Signal(bool)
    screen_config_requested = Signal(dict)
    screenshot_captured = Signal(str, bytes)  # filename, jpeg_bytes
    frame_received = Signal(bytes)  # raw jpeg bytes for Home preview thumbnails

    def __init__(self, interactive: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._interactive = interactive
        self._fs_host: Optional[_FullscreenHost] = None
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)

        # Control toolbar card (2 compact rows to prevent button clipping)
        self._ctrl = QFrame()
        self._ctrl.setObjectName("card")
        cv = QVBoxLayout(self._ctrl)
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
        self.quality_box.addItem("Sharp 1080p", (12, 1920, 76))
        self.quality_box.addItem("Balanced HD", (12, 1600, 72))
        self.quality_box.addItem("Fast", (15, 1280, 64))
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

        self.fill_btn = QPushButton("Fill Screen")
        self.fill_btn.setCheckable(True)
        self.fill_btn.setToolTip("Toggle Fit (keep aspect ratio) vs Fill (edge-to-edge)")
        self.fill_btn.toggled.connect(self._on_fill_toggled)
        row2.addWidget(self.fill_btn)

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

        self.fs_btn = QPushButton("Fullscreen (F11)")
        self.fs_btn.clicked.connect(self._toggle_fullscreen)
        row2.addWidget(self.fs_btn)
        cv.addLayout(row2)
        self._layout.addWidget(self._ctrl)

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
        self._ann_card = QFrame()
        self._ann_card.setObjectName("card")
        al = QHBoxLayout(self._ann_card)
        al.setContentsMargins(6, 6, 6, 6)
        al.addWidget(self.ann_toolbar)
        self._layout.addWidget(self._ann_card)
        self._layout.addWidget(self.canvas, 1)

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
        if self.canvas.paused:
            return
        data_b64 = msg.get("data", "")
        if not data_b64:
            return
        try:
            raw = base64.b64decode(data_b64)
            img = QImage.fromData(raw, "JPEG")
            if not img.isNull():
                self.canvas.set_frame(QPixmap.fromImage(img))
                self.frame_received.emit(raw)
        except Exception:
            pass

    def _on_monitor_changed(self) -> None:
        idx = self.monitor_box.currentData() or 1
        self.canvas.monitor_index = int(idx)
        self.screen_config_requested.emit({"type": "screen_config", "monitor_index": int(idx)})

    def _on_quality_changed(self, _idx: int = -1) -> None:
        val = self.quality_box.currentData()
        if val:
            fps, mw, q = val
            self.screen_config_requested.emit({"type": "screen_config", "fps": fps, "max_width": mw, "quality": q})
        if self._fs_host:
            self._fs_host.quality_box.blockSignals(True)
            self._fs_host.quality_box.setCurrentIndex(self.quality_box.currentIndex())
            self._fs_host.quality_box.blockSignals(False)

    def _on_fs_quality_changed(self, idx: int) -> None:
        self.quality_box.setCurrentIndex(idx)

    def _on_pause(self, checked: bool) -> None:
        self.canvas.paused = checked
        self.pause_btn.setText("Resume View" if checked else "Pause View")
        if self._fs_host:
            self._fs_host.pause_btn.blockSignals(True)
            self._fs_host.pause_btn.setChecked(checked)
            self._fs_host.pause_btn.setText("Resume" if checked else "Pause")
            self._fs_host.pause_btn.blockSignals(False)

    def _on_fill_toggled(self, checked: bool) -> None:
        self.canvas.set_fill_mode(checked)
        self.fill_btn.setText("Fit Screen" if checked else "Fill Screen")
        if self._fs_host:
            self._fs_host.fill_btn.blockSignals(True)
            self._fs_host.fill_btn.setChecked(checked)
            self._fs_host.fill_btn.setText("Fit Screen" if checked else "Fill Screen")
            self._fs_host.fill_btn.blockSignals(False)

    def _send_clipboard(self) -> None:
        txt, ok = QInputDialog.getMultiLineText(self, "Paste to Student", "Text to paste at remote cursor:")
        if ok and txt:
            self.input_event.emit({"type": "input_event", "action": "clipboard_paste", "text": txt})

    def capture_screenshot(self) -> None:
        comp = self.canvas.overlay.render_composite(self.canvas.current_pixmap())
        default_dir = get_local_snapshots_dir()
        parent = self._fs_host or self
        path, _ = QFileDialog.getSaveFileName(parent, "Save Screenshot", str(default_dir / "lesson_screenshot.png"), "PNG Images (*.png)")
        if path:
            comp.save(path, "PNG")
            QMessageBox.information(parent, "Saved", f"Screenshot saved to:\n{path}")

    def _toggle_fullscreen(self) -> None:
        if self._fs_host is not None:
            self._exit_fullscreen()
            return
        host = _FullscreenHost(interactive=self._interactive)
        host.exit_requested.connect(self._exit_fullscreen)
        host.fill_btn.setChecked(self.canvas.fill_mode)
        host.fill_btn.setText("Fit Screen" if self.canvas.fill_mode else "Fill Screen")
        host.fill_btn.toggled.connect(self._on_fill_toggled)
        host.quality_box.setCurrentIndex(self.quality_box.currentIndex())
        host.quality_box.currentIndexChanged.connect(self._on_fs_quality_changed)
        host.ann_btn.setChecked(self.canvas.overlay.active)
        host.ann_btn.toggled.connect(self.ann_toolbar.toggle_btn.setChecked)
        host.pause_btn.setChecked(self.canvas.paused)
        host.pause_btn.setText("Resume" if self.canvas.paused else "Pause")
        host.pause_btn.toggled.connect(self._on_pause)
        if host.vscode_btn:
            host.vscode_btn.clicked.connect(lambda: self.input_event.emit({"type": "input_event", "action": "open_vscode"}))
        host.shot_btn.clicked.connect(self.capture_screenshot)

        # Move the live canvas into the frameless fullscreen host
        self._layout.removeWidget(self.canvas)
        host.root.addWidget(self.canvas, 1)
        self._fs_host = host
        self.canvas.set_fill_mode(True)  # Edge-to-edge by default in fullscreen
        self.fill_btn.blockSignals(True)
        self.fill_btn.setChecked(True)
        self.fill_btn.setText("Fit Screen")
        self.fill_btn.blockSignals(False)
        host.fill_btn.blockSignals(True)
        host.fill_btn.setChecked(True)
        host.fill_btn.setText("Fit Screen")
        host.fill_btn.blockSignals(False)
        host.showFullScreen()
        self.canvas.setFocus()

    def _exit_fullscreen(self) -> None:
        if self._fs_host is None:
            return
        host = self._fs_host
        self._fs_host = None
        host.root.removeWidget(self.canvas)
        self._layout.addWidget(self.canvas, 1)
        self.canvas.set_fill_mode(False)
        self.fill_btn.blockSignals(True)
        self.fill_btn.setChecked(False)
        self.fill_btn.setText("Fill Screen")
        self.fill_btn.blockSignals(False)
        host.close()
        host.deleteLater()
        self.canvas.setFocus()

    def set_latency(self, ms: int) -> None:
        color = "#22C55E" if ms < 120 else ("#F59E0B" if ms < 300 else "#EF4444")
        self.quality_lbl.setText(f"{ms} ms")
        self.quality_lbl.setStyleSheet(f"color:{color}; font-weight:600;")
