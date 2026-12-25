"""Multi-monitor live screen capture with persistent MSS handle, crisp 4:4:4 JPEG for code text,
and fast frame-change deduplication so unchanged screens consume zero extra bandwidth.
"""

from __future__ import annotations

import base64
import io
import logging
import threading
import time
from typing import Callable, Optional

from PIL import Image

logger = logging.getLogger("studio.screen")

_tls = threading.local()


def _get_mss():
    """Reuse a thread-local MSS instance (5-10x faster than recreating GDI handles per frame)."""
    import mss

    sct = getattr(_tls, "sct", None)
    if sct is None:
        sct = mss.MSS()
        _tls.sct = sct
    return sct


def _reset_mss() -> None:
    sct = getattr(_tls, "sct", None)
    if sct is not None:
        try:
            sct.close()
        except Exception:
            pass
        _tls.sct = None


def _fast_bgra_fingerprint(raw: bytes) -> int:
    """Sub-millisecond fingerprint across the frame buffer to detect idle/unchanged screens."""
    n = len(raw)
    if n == 0:
        return 0
    step = max(1, n // 2048)
    return hash(memoryview(raw)[::step].tobytes())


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


def capture_monitor_jpeg(
    monitor_index: int = 1,
    max_width: int = 1600,
    quality: int = 72,
    subsampling: int = 0,
) -> tuple[bytes, int, int, int]:
    """Capture a monitor and return (jpeg_bytes, original_width, original_height, fingerprint).

    Uses subsampling=0 (4:4:4 chroma) by default so colored code text stays razor-sharp
    AND PIL encodes ~5x faster than 4:2:0 on high-resolution screenshots.
    """
    try:
        sct = _get_mss()
        idx = max(1, min(monitor_index, len(sct.monitors) - 1))
        mon = sct.monitors[idx]
        shot = sct.grab(mon)
        raw_bgra = shot.bgra
        fp = _fast_bgra_fingerprint(raw_bgra)
        img = Image.frombytes("RGB", shot.size, raw_bgra, "raw", "BGRX")
        orig_w, orig_h = img.size
        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            img = img.resize((max_width, max(1, int(orig_h * ratio))), Image.Resampling.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(40, min(92, quality)), optimize=False, subsampling=subsampling)
        return buf.getvalue(), orig_w, orig_h, fp
    except Exception as exc:
        logger.debug("mss capture failed (%s); resetting handle and falling back to ImageGrab", exc)
        _reset_mss()
        from PIL import ImageGrab

        img = ImageGrab.grab().convert("RGB")
        orig_w, orig_h = img.size
        if orig_w > max_width:
            ratio = max_width / float(orig_w)
            img = img.resize((max_width, max(1, int(orig_h * ratio))), Image.Resampling.BILINEAR)
        raw_rgb = img.tobytes()
        fp = _fast_bgra_fingerprint(raw_rgb)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(40, min(92, quality)), optimize=False, subsampling=subsampling)
        return buf.getvalue(), orig_w, orig_h, fp


class ScreenStreamer:
    """Background thread that streams crisp screen frames with idle-frame deduplication."""

    def __init__(self, on_frame: Callable[[dict], None]) -> None:
        self._on_frame = on_frame
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.monitor_index = 1
        self.fps = 12
        self.max_width = 1600
        self.quality = 72
        self._last_fp: Optional[int] = None
        self._last_sent_ts = 0.0

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._last_fp = None
        self._last_sent_ts = 0.0
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def configure(
        self,
        monitor_index: Optional[int] = None,
        fps: Optional[int] = None,
        max_width: Optional[int] = None,
        quality: Optional[int] = None,
    ) -> None:
        if monitor_index is not None:
            self.monitor_index = max(1, int(monitor_index))
        if fps is not None:
            self.fps = max(1, min(20, int(fps)))
        if max_width is not None:
            self.max_width = max(800, min(1920, int(max_width)))
        if quality is not None:
            self.quality = max(40, min(90, int(quality)))
        # Force immediate resend with new settings
        self._last_fp = None

    def _loop(self) -> None:
        seq = 0
        try:
            while self._running:
                t0 = time.monotonic()
                try:
                    sct = _get_mss()
                    idx = max(1, min(self.monitor_index, len(sct.monitors) - 1))
                    mon = sct.monitors[idx]
                    shot = sct.grab(mon)
                    raw_bgra = shot.bgra
                    fp = _fast_bgra_fingerprint(raw_bgra)
                    now = time.monotonic()
                    # Skip encoding & sending identical idle frames (keep a 2.0s refresh heartbeat)
                    if fp == self._last_fp and (now - self._last_sent_ts) < 2.0:
                        elapsed = now - t0
                        interval = 1.0 / max(1, self.fps)
                        if elapsed < interval:
                            time.sleep(interval - elapsed)
                        continue
                    img = Image.frombytes("RGB", shot.size, raw_bgra, "raw", "BGRX")
                    orig_w, orig_h = img.size
                    if orig_w > self.max_width:
                        ratio = self.max_width / float(orig_w)
                        img = img.resize((self.max_width, max(1, int(orig_h * ratio))), Image.Resampling.BILINEAR)
                    buf = io.BytesIO()
                    img.save(buf, format="JPEG", quality=self.quality, optimize=False, subsampling=0)
                    jpg = buf.getvalue()
                    self._last_fp = fp
                    self._last_sent_ts = now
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
                    logger.debug("Fast capture loop error (%s); resetting MSS", exc)
                    _reset_mss()
                    time.sleep(0.25)
                elapsed = time.monotonic() - t0
                interval = 1.0 / max(1, self.fps)
                if elapsed < interval:
                    time.sleep(interval - elapsed)
        finally:
            _reset_mss()
