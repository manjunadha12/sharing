"""Real-time voice audio engine (microphone capture & speaker playback via sounddevice)."""

from __future__ import annotations

import base64
import logging
import queue
import threading
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger("studio.audio")

SAMPLE_RATE = 16000
CHANNELS = 1
BLOCK_SIZE = 1024  # ~64 ms chunks

try:
    import sounddevice as sd
    HAS_AUDIO = True
except Exception:
    sd = None
    HAS_AUDIO = False


def list_audio_devices() -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    if not HAS_AUDIO:
        return [], []
    inputs: list[tuple[int, str]] = []
    outputs: list[tuple[int, str]] = []
    try:
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_input_channels", 0) > 0:
                inputs.append((idx, str(dev["name"])))
            if dev.get("max_output_channels", 0) > 0:
                outputs.append((idx, str(dev["name"])))
    except Exception as exc:
        logger.warning("Audio device query failed: %s", exc)
    return inputs, outputs


class VoiceEngine:
    def __init__(
        self,
        on_mic_chunk: Callable[[dict], None],
        on_level: Optional[Callable[[float], None]] = None,
    ) -> None:
        self._on_mic_chunk = on_mic_chunk
        self._on_level = on_level
        self.muted = True
        self.speaker_muted = False
        self.volume = 0.9
        self.input_device: Optional[int] = None
        self.output_device: Optional[int] = None

        self._running = False
        self._in_stream = None
        self._out_stream = None
        self._play_queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=40)
        self._lock = threading.Lock()

    @property
    def available(self) -> bool:
        return HAS_AUDIO

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> tuple[bool, str]:
        if not HAS_AUDIO:
            return False, "Audio driver (sounddevice) is not available on this system."
        with self._lock:
            if self._running:
                return True, "Already active"
            try:
                self._out_stream = sd.OutputStream(
                    samplerate=SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=BLOCK_SIZE,
                    device=self.output_device,
                    callback=self._out_callback,
                )
                self._in_stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=BLOCK_SIZE,
                    device=self.input_device,
                    callback=self._in_callback,
                )
                self._out_stream.start()
                self._in_stream.start()
                self._running = True
                return True, "Voice active"
            except Exception as exc:
                self.stop()
                return False, f"Could not start audio devices: {exc}"

    def stop(self) -> None:
        self._running = False
        for stream in (self._in_stream, self._out_stream):
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass
        self._in_stream = None
        self._out_stream = None
        while not self._play_queue.empty():
            try:
                self._play_queue.get_nowait()
            except queue.Empty:
                break

    def _in_callback(self, indata, _frames, _time_info, status) -> None:
        if status:
            return
        if self.muted:
            if self._on_level:
                self._on_level(0.0)
            return
        samples = np.asarray(indata, dtype=np.int16).flatten()
        rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)) / 32768.0)
        if self._on_level:
            self._on_level(min(1.0, rms * 4.0))
        # Noise gate to avoid flooding bandwidth with silence
        if rms < 0.004:
            return
        encoded = base64.b64encode(samples.tobytes()).decode("ascii")
        self._on_mic_chunk({"type": "audio_chunk", "sr": SAMPLE_RATE, "pcm": encoded})

    def _out_callback(self, outdata, frames, _time_info, _status) -> None:
        if self.speaker_muted:
            outdata.fill(0)
            return
        try:
            data = self._play_queue.get_nowait()
        except queue.Empty:
            outdata.fill(0)
            return
        if len(data) < frames:
            padded = np.zeros(frames, dtype=np.int16)
            padded[: len(data)] = data
            data = padded
        scaled = np.clip(data[:frames].astype(np.float32) * self.volume, -32768, 32767).astype(np.int16)
        outdata[:, 0] = scaled

    def play_remote_chunk(self, msg: dict) -> None:
        if not self._running or self.speaker_muted:
            return
        pcm_b64 = msg.get("pcm", "")
        if not pcm_b64:
            return
        try:
            raw = base64.b64decode(pcm_b64.encode("ascii"))
            arr = np.frombuffer(raw, dtype=np.int16).copy()
            if self._play_queue.full():
                try:
                    self._play_queue.get_nowait()
                except queue.Empty:
                    pass
            self._play_queue.put_nowait(arr)
        except Exception:
            pass
