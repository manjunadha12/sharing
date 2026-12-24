"""Studio Modern UI Voice & Chat Panel matching reference-images/04-productivity-tools.png."""

from __future__ import annotations

import html
from datetime import datetime
from typing import Optional

from PySide6.QtCore import Q_ARG, QMetaObject, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from shared.audio_engine import VoiceEngine, list_audio_devices
from shared.widgets.flow_layout import FlowLayout


class ChatVoicePanel(QWidget):
    send_chat = Signal(str, str)
    send_audio_chunk = Signal(dict)
    share_screenshot_requested = Signal()
    attach_file_requested = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.voice = VoiceEngine(
            on_mic_chunk=self.send_audio_chunk.emit,
            on_level=self._on_mic_level_thread,
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        hdr = QHBoxLayout()
        tc = QVBoxLayout()
        tc.setSpacing(2)
        t = QLabel("Voice & Chat")
        t.setTextFormat(Qt.TextFormat.PlainText)
        t.setProperty("role", "title")
        sub = QLabel("Class discussion and real-time voice communication.")
        sub.setProperty("role", "subhead")
        tc.addWidget(t)
        tc.addWidget(sub)
        hdr.addLayout(tc, 1)

        self.voice_status_pill = QLabel("Voice disconnected")
        self.voice_status_pill.setProperty("role", "offline")
        hdr.addWidget(self.voice_status_pill)

        self.voice_toggle = QPushButton("Join voice")
        self.voice_toggle.setCheckable(True)
        self.voice_toggle.setProperty("variant", "primary")
        self.voice_toggle.toggled.connect(self._toggle_voice)
        hdr.addWidget(self.voice_toggle)
        root.addLayout(hdr)

        # Compact audio device controls card
        audio_card = QFrame()
        audio_card.setObjectName("card")
        al = FlowLayout(audio_card, margin=12, h_spacing=8, v_spacing=6)
        al.addWidget(QLabel("Mic:"))
        self.mic_box = QComboBox()
        self.mic_box.setMinimumWidth(140)
        self.mic_box.setMaximumWidth(210)
        al.addWidget(self.mic_box)
        al.addWidget(QLabel("Speaker:"))
        self.spk_box = QComboBox()
        self.spk_box.setMinimumWidth(140)
        self.spk_box.setMaximumWidth(210)
        al.addWidget(self.spk_box)

        inputs, outputs = list_audio_devices()
        for idx, name in inputs:
            self.mic_box.addItem(name[:40], idx)
        for idx, name in outputs:
            self.spk_box.addItem(name[:40], idx)
        self.mic_box.currentIndexChanged.connect(self._update_devices)
        self.spk_box.currentIndexChanged.connect(self._update_devices)

        self.mute_btn = QPushButton("Mic: Muted")
        self.mute_btn.setCheckable(True)
        self.mute_btn.setChecked(True)
        self.mute_btn.toggled.connect(self._toggle_mute)
        al.addWidget(self.mute_btn)

        self.spk_mute_btn = QPushButton("Speaker: On")
        self.spk_mute_btn.setCheckable(True)
        self.spk_mute_btn.toggled.connect(self._toggle_spk_mute)
        al.addWidget(self.spk_mute_btn)

        al.addWidget(QLabel("Vol:"))
        vol = QSlider(Qt.Orientation.Horizontal)
        vol.setRange(0, 100)
        vol.setValue(90)
        vol.setFixedWidth(80)
        vol.valueChanged.connect(lambda v: setattr(self.voice, "volume", v / 100.0))
        al.addWidget(vol)

        self.level_bar = QProgressBar()
        self.level_bar.setRange(0, 100)
        self.level_bar.setTextVisible(False)
        self.level_bar.setFixedWidth(80)
        al.addWidget(self.level_bar)
        root.addWidget(audio_card)

        # Chat messages card
        chat_card = QFrame()
        chat_card.setObjectName("card")
        cl = QVBoxLayout(chat_card)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(12)

        ch_lbl = QLabel("Messages")
        ch_lbl.setProperty("role", "section")
        cl.addWidget(ch_lbl)

        self.history = QTextBrowser()
        self.history.setOpenExternalLinks(True)
        self.history.setMinimumHeight(320)
        cl.addWidget(self.history, 1)

        send_row = QHBoxLayout()
        attach_btn = QPushButton("Attach")
        attach_btn.clicked.connect(self.attach_file_requested.emit)
        shot_btn = QPushButton("Screenshot")
        shot_btn.clicked.connect(self.share_screenshot_requested.emit)
        self.msg_input = QLineEdit()
        self.msg_input.setPlaceholderText("Type a message…")
        self.msg_input.returnPressed.connect(self._send_text)
        send_btn = QPushButton("Send  →")
        send_btn.setProperty("variant", "primary")
        send_btn.clicked.connect(self._send_text)

        send_row.addWidget(attach_btn)
        send_row.addWidget(shot_btn)
        send_row.addWidget(self.msg_input, 1)
        send_row.addWidget(send_btn)
        cl.addLayout(send_row)
        root.addWidget(chat_card, 1)

    def _on_mic_level_thread(self, level: float) -> None:
        QMetaObject.invokeMethod(self.level_bar, "setValue", Qt.ConnectionType.QueuedConnection, Q_ARG(int, int(level * 100)))

    def _update_devices(self) -> None:
        self.voice.input_device = self.mic_box.currentData()
        self.voice.output_device = self.spk_box.currentData()

    def _toggle_voice(self, checked: bool) -> None:
        if checked:
            self._update_devices()
            ok, msg = self.voice.start()
            if ok:
                self.voice_toggle.setText("Leave voice")
                self.voice_status_pill.setText("Voice active")
                self.voice_status_pill.setProperty("role", "live")
                self.mute_btn.setChecked(False)
            else:
                self.voice_status_pill.setText(msg)
                self.voice_toggle.blockSignals(True)
                self.voice_toggle.setChecked(False)
                self.voice_toggle.blockSignals(False)
        else:
            self.voice.stop()
            self.voice_toggle.setText("Join voice")
            self.voice_status_pill.setText("Voice disconnected")
            self.voice_status_pill.setProperty("role", "offline")
            self.level_bar.setValue(0)
        self.voice_status_pill.style().unpolish(self.voice_status_pill)
        self.voice_status_pill.style().polish(self.voice_status_pill)

    def _toggle_mute(self, muted: bool) -> None:
        self.voice.muted = muted
        self.mute_btn.setText("Mic: Muted" if muted else "Mic: Live")

    def _toggle_spk_mute(self, muted: bool) -> None:
        self.voice.speaker_muted = muted
        self.spk_mute_btn.setText("Speaker: Muted" if muted else "Speaker: On")

    def _send_text(self) -> None:
        text = self.msg_input.text().strip()
        if not text:
            return
        self.msg_input.clear()
        self.send_chat.emit(text, "text")

    def append_message(self, msg: dict) -> None:
        sender = html.escape(str(msg.get("sender_name", "User")))
        role = msg.get("sender_role", "")
        body = html.escape(str(msg.get("body", ""))).replace("\n", "<br>")
        ts = str(msg.get("created_at", ""))[:19].replace("T", " ") or datetime.now().strftime("%H:%M:%S")
        bubble_bg = "#F0EFFF" if role == "teacher" else "#F5F6FA"
        name_col = "#5545E8" if role == "teacher" else "#067B55"
        self.history.append(
            f'<div style="background:{bubble_bg}; border:1px solid #DDE1EB; border-radius:9px; padding:8px 12px; margin-bottom:8px;">'
            f'<span style="color:{name_col}; font-weight:700;">{sender}</span> '
            f'<span style="color:#686E80; font-size:11px;">{role} • {ts}</span><br>'
            f'<span style="color:#181B29;">{body}</span></div>'
        )

    def load_history(self, messages: list[dict]) -> None:
        self.history.clear()
        for m in messages:
            self.append_message(m)

    def play_audio(self, msg: dict) -> None:
        self.voice.play_remote_chunk(msg)
