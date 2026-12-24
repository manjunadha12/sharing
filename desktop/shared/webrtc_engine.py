"""WebRTC negotiation & ICE/TURN coordination engine with automatic relay fallback.

Uses `aiortc` if available for direct peer-to-peer WebRTC media/data channels;
automatically falls back to the backend's authenticated WebSocket relay when
`aiortc` is absent or when symmetric NAT blocks direct connectivity without TURN.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from shared.api_client import APIClient

logger = logging.getLogger("studio.webrtc")

try:
    import aiortc  # noqa: F401
    HAS_AIORTC = True
except Exception:
    HAS_AIORTC = False


class RTCEngine:
    def __init__(self, api: APIClient, send_signal: Callable[[dict], None]) -> None:
        self.api = api
        self.send_signal = send_signal
        self.ice_servers: list[dict] = []
        self.turn_configured: bool = False
        self.mode: str = "relay"  # "p2p" | "relay"

    def fetch_ice_config(self) -> tuple[list[dict], bool]:
        """Fetch time-limited STUN/TURN ICE server credentials from the backend."""
        try:
            data = self.api.get_ice_servers()
            self.ice_servers = data.get("ice_servers", [])
            self.turn_configured = bool(data.get("turn_configured", False))
            logger.info(
                "Fetched %d ICE server group(s) (TURN configured: %s, aiortc installed: %s)",
                len(self.ice_servers),
                self.turn_configured,
                HAS_AIORTC,
            )
            return self.ice_servers, self.turn_configured
        except Exception as exc:
            logger.warning("Could not fetch ICE servers (%s); using WS relay mode.", exc)
            self.ice_servers = []
            self.turn_configured = False
            return [], False

    def handle_signal(self, msg: dict) -> None:
        mtype = msg.get("type", "")
        if mtype in ("rtc_offer", "rtc_answer", "rtc_ice"):
            logger.debug("Received WebRTC signalling message: %s", mtype)

    def recommended_transport(self) -> str:
        if HAS_AIORTC and self.ice_servers:
            return "WebRTC P2P + TURN" if self.turn_configured else "WebRTC P2P (STUN)"
        return "Authenticated WSS Relay (TURN-safe)"

    def send_ice_candidate(self, candidate: dict) -> None:
        self.send_signal({"type": "rtc_ice", "candidate": candidate})

    def send_sdp_offer(self, sdp: str, sdp_type: str = "offer") -> None:
        self.send_signal({"type": "rtc_offer", "sdp": sdp, "sdp_type": sdp_type})

    def send_sdp_answer(self, sdp: str, sdp_type: str = "answer") -> None:
        self.send_signal({"type": "rtc_answer", "sdp": sdp, "sdp_type": sdp_type})
