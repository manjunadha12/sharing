"""Multi-monitor live screen capture with adaptive resolution and JPEG compression."""

from __future__ import annotations

import base64
import io
import logging
import threading
import time
from typing import Callable, Optional

from PIL import Image

logger = logging.getLogger("studio.screen")


def list_monitors() -> list[dict]:
    """Return available physical monitors (1-indexed for mss)."""
    try:
        import mss
        with mss.MSS() as sct:
            result = []
            for idx, mon in enumerate(sct.monitors[1:], start=1):
                result.append(
                    {
                        "index": idx,
                        "name": f"Display {idx} ({mon['width']}x{mon['height']})",
                        "width": mon["width"],
                        "height": mon["height"],
                        "left": mon["left"],
                        "top": mon["top"],
                    }
                )
            return result or [{"index": 1, "name": "Primary Display", "width": 1280, "height": 720, "left": 0, "top": 0}]
    except Exception as exc:
        logger.warning("Failed to list monitors via mss: %s", exc)
        return [{"index": 1, "name": "Primary Display", "width": 1280, "height": 720, "left": 0, "top": 0}]


def capture_monitor_jpeg(monitor_index: int = 1, max_width: int = 1280, quality: int = 62) -> tuple[bytes, int, int]:
    """Capture a monitor and return (jpeg_bytes, original_width, original_height)."""
    try:
        import mss
        with mss.MSS() as sct:
            idx = max(1, min(monitor_index, len(sct.monitors) - 1))
            mon = sct.monitors[idx]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            orig_w, orig_h = img.size
            if orig_w > max_width:
                ratio = max_width / float(orig_w)
                img = img.resize((max_width, int(orig_h * ratio)), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=max(25, min(95, quality)), optimize=False)
            return buf.getvalue(), orig_w, orig_h
    except Exception as exc:
        logger.debug("mss capture failed (%s); falling back to PIL ImageGrab", exc)
        from PIL import ImageGrab
        img = ImageGrab.grab().convert("RGB")
        orig_w, orig_h = img.size
        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            img = img.resize((max_width, int(orig_h * ratio)), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(25, min(95, quality)))
        return buf.getvalue(), orig_w, orig_h


class ScreenStreamer:
    """Background thread that streams screen frames at an adaptive FPS."""

    def __init__(self, on_frame: Callable[[dict], None]) -> None:
        self._on_frame = on_frame
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.monitor_index = 1
        self.fps = 8
        self.max_width = 1280
        self.quality = 62

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def configure(self, monitor_index: Optional[int] = None, fps: Optional[int] = None, max_width: Optional[int] = None, quality: Optional[int] = None) -> None:
        if monitor_index is not None:
            self.monitor_index = max(1, int(monitor_index))
        if fps is not None:
            self.fps = max(1, min(20, int(fps)))
        if max_width is not None:
            self.max_width = max(640, min(1920, int(max_width)))
        if quality is not None:
            self.quality = max(30, min(90, int(quality)))

    def _loop(self) -> None:
        seq = 0
        while self._running:
            t0 = time.monotonic()
            try:
                jpg, orig_w, orig_h = capture_monitor_jpeg(
                    monitor_index=self.monitor_index,
                    max_width=self.max_width,
                    quality=self.quality,
                )
                seq += 1
                self._on_frame(
                    {
                        "type": "screen_frame",
                        "seq": seq,
                        "monitor": self.monitor_index,
                        "orig_w": orig_w,
                        "orig_h": orig_h,
                        "data": base64.b64encode(jpg).decode("ascii"),
                        "ts": time.time(),
                    }
                )
            except Exception as exc:
                logger.warning("Screen capture error: %s", exc)
                time.sleep(0.5)
            elapsed = time.monotonic() - t0
            interval = 1.0 / max(1, self.fps)
            if elapsed < interval:
                time.sleep(interval - elapsed)
