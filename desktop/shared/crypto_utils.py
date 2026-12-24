"""Cryptographic integrity and symmetric payload encryption helpers."""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def derive_session_key(session_id: str, shared_secret: str) -> bytes:
    """Derive a 256-bit AES-GCM key from session metadata."""
    return hashlib.sha256(f"{session_id}:{shared_secret}".encode("utf-8")).digest()


def encrypt_bytes(data: bytes, key: bytes) -> bytes:
    nonce = os.urandom(12)
    ct = AESGCM(key).encrypt(nonce, data, None)
    return nonce + ct


def decrypt_bytes(blob: bytes, key: bytes) -> bytes:
    nonce, ct = blob[:12], blob[12:]
    return AESGCM(key).decrypt(nonce, ct, None)


def encrypt_text(text: str, key: bytes) -> str:
    return base64.b64encode(encrypt_bytes(text.encode("utf-8"), key)).decode("ascii")


def decrypt_text(token: str, key: bytes) -> str:
    return decrypt_bytes(base64.b64decode(token.encode("ascii")), key).decode("utf-8")
