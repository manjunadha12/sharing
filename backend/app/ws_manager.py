"""WebSocket room manager for real-time signalling, screen relay, sync, chat, and permissions."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import WebSocket

logger = logging.getLogger("studio.ws")


@dataclass
class PeerConnection:
    websocket: WebSocket
    user_id: str
    display_name: str
    role: str  # teacher | student


@dataclass
class SessionRoom:
    session_id: str
    peers: Dict[str, PeerConnection] = field(default_factory=dict)  # user_id -> PeerConnection
    # Latest collaborative state for instant catch-up upon reconnect
    annotations: List[dict[str, Any]] = field(default_factory=list)
    whiteboard_ops: List[dict[str, Any]] = field(default_factory=list)
    active_code_demo: Optional[dict[str, Any]] = None
    last_screen_config: Optional[dict[str, Any]] = None
    # Fast in-memory permission cache (updated immediately on every mutation + 1s TTL)
    cached_perms: Optional[dict[str, Any]] = None
    cached_perms_ts: float = 0.0


class RoomManager:
    def __init__(self) -> None:
        self._rooms: Dict[str, SessionRoom] = {}
        self._lock = asyncio.Lock()

    async def connect(self, session_id: str, peer: PeerConnection) -> SessionRoom:
        async with self._lock:
            room = self._rooms.setdefault(session_id, SessionRoom(session_id=session_id))
            old = room.peers.get(peer.user_id)
            if old and old.websocket is not peer.websocket:
                try:
                    await old.websocket.close(code=4000, reason="Replaced by new connection")
                except Exception:
                    pass
            room.peers[peer.user_id] = peer
            return room

    async def disconnect(self, session_id: str, user_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            room = self._rooms.get(session_id)
            if not room:
                return
            current = room.peers.get(user_id)
            if current and current.websocket is websocket:
                del room.peers[user_id]
            if not room.peers:
                # Keep empty rooms cleaned up only when explicitly ended; preserve transient annotations briefly
                pass

    def get_room(self, session_id: str) -> Optional[SessionRoom]:
        return self._rooms.get(session_id)

    def clear_room(self, session_id: str) -> None:
        self._rooms.pop(session_id, None)

    def update_room_perms(self, session_id: str, perms: dict[str, Any]) -> None:
        room = self._rooms.get(session_id)
        if room is not None:
            room.cached_perms = dict(perms)
            room.cached_perms_ts = time.monotonic()

    def get_presence(self, session_id: str) -> List[dict[str, Any]]:
        room = self._rooms.get(session_id)
        if not room:
            return []
        return [
            {
                "user_id": p.user_id,
                "display_name": p.display_name,
                "role": p.role,
            }
            for p in room.peers.values()
        ]

    async def send_to_user(self, session_id: str, user_id: str, message: dict[str, Any]) -> bool:
        room = self._rooms.get(session_id)
        if not room:
            return False
        peer = room.peers.get(user_id)
        if not peer:
            return False
        try:
            await peer.websocket.send_json(message)
            return True
        except Exception as exc:
            logger.debug("Failed to send WS message to %s: %s", user_id, exc)
            return False

    async def broadcast(
        self,
        session_id: str,
        message: dict[str, Any],
        exclude_user_id: Optional[str] = None,
    ) -> None:
        room = self._rooms.get(session_id)
        if not room:
            return
        targets = [
            p for uid, p in list(room.peers.items()) if uid != exclude_user_id
        ]
        for peer in targets:
            try:
                await peer.websocket.send_json(message)
            except Exception as exc:
                logger.debug("Broadcast error to %s in %s: %s", peer.user_id, session_id, exc)

    async def broadcast_to_role(self, session_id: str, role: str, message: dict[str, Any]) -> None:
        room = self._rooms.get(session_id)
        if not room:
            return
        for peer in list(room.peers.values()):
            if peer.role == role:
                try:
                    await peer.websocket.send_json(message)
                except Exception as exc:
                    logger.debug("Role broadcast error to %s: %s", peer.user_id, exc)


room_manager = RoomManager()
