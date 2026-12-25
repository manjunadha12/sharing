"""Threaded QObject WebSocket client with auto-reconnect, heartbeat, and latency telemetry."""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
import time
from typing import Any

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger("studio.ws_client")


class StudioWebSocketClient(QObject):
    connected = Signal(dict)
    disconnected = Signal(str)
    reconnecting = Signal(int)
    message_received = Signal(dict)
    latency_updated = Signal(int)  # ms RTT

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._url = ""
        self._token = ""
        self._running = False
        self._thread: threading.Thread | None = None
        self._outbox: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=500)
        self._is_connected = False

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def start(self, ws_url: str, token: str) -> None:
        self.stop()
        self._url = ws_url
        self._token = token
        self._running = True
        self._outbox = queue.Queue(maxsize=500)
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._is_connected = False
        try:
            self._outbox.put_nowait(None)
        except queue.Full:
            pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def send(self, payload: dict[str, Any]) -> bool:
        if not self._running:
            return False
        # Aggressively drop stale screen/audio frames when backpressured so mouse, keyboard, and chat stay instant
        if payload.get("type") in ("screen_frame", "audio_chunk") and self._outbox.qsize() > 2:
            return False
        try:
            self._outbox.put_nowait(payload)
            return True
        except queue.Full:
            return False

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        finally:
            loop.close()

    async def _main(self) -> None:
        import websockets

        attempt = 0
        sep = "&" if "?" in self._url else "?"
        full_url = f"{self._url}{sep}token={self._token}"

        while self._running:
            try:
                async with websockets.connect(
                    full_url,
                    max_size=4 * 1024 * 1024,
                    ping_interval=20,
                    ping_timeout=20,
                ) as ws:
                    attempt = 0
                    self._is_connected = True

                    sender_task = asyncio.create_task(self._sender(ws))
                    ping_task = asyncio.create_task(self._pinger(ws))
                    try:
                        async for raw in ws:
                            if not self._running:
                                break
                            try:
                                msg = json.loads(raw)
                            except Exception:
                                continue
                            mtype = msg.get("type")
                            if mtype == "pong" and msg.get("ts"):
                                rtt = int((time.time() - float(msg["ts"])) * 1000)
                                self.latency_updated.emit(max(1, rtt))
                                continue
                            if mtype == "connected":
                                self.connected.emit(msg)
                            self.message_received.emit(msg)
                    finally:
                        sender_task.cancel()
                        ping_task.cancel()
                        self._is_connected = False
            except Exception as exc:
                self._is_connected = False
                if not self._running:
                    break
                attempt += 1
                self.reconnecting.emit(attempt)
                logger.warning("WS connection lost (%s); reconnect attempt %d", exc, attempt)
                await asyncio.sleep(min(8.0, 1.0 * attempt))

        self._is_connected = False
        self.disconnected.emit("Disconnected")

    async def _sender(self, ws) -> None:
        while self._running:
            try:
                item = self._outbox.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.012)
                continue
            if item is None:
                return
            # Latest-frame-wins: drain queued older screen_frames while preserving all other events in order
            if item.get("type") == "screen_frame":
                latest_frame = item
                deferred = []
                while True:
                    try:
                        nxt = self._outbox.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is None:
                        return
                    if nxt.get("type") == "screen_frame":
                        latest_frame = nxt
                    else:
                        deferred.append(nxt)
                for ev in deferred:
                    try:
                        await ws.send(json.dumps(ev))
                    except Exception:
                        return
                item = latest_frame
            try:
                await ws.send(json.dumps(item))
            except Exception:
                return

    async def _pinger(self, ws) -> None:
        while self._running:
            await asyncio.sleep(5.0)
            try:
                await ws.send(json.dumps({"type": "ping", "ts": time.time()}))
            except Exception:
                return
