"""Authenticated symmetric encryption for secrets (docs/14 §14.2.1).

HMAC-SHA256-CTR: PBKDF2 key derivation, SHA256 keystream, HMAC authentication.
No external deps — stdlib only. Stores as base64 URL-safe strings.

Layout of a ciphertext blob: nonce(16) || mac(32) || ciphertext(N)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os


def _derive(master: str, nonce: bytes) -> bytes:
    """Derive a 32-byte key from the master key + nonce via PBKDF2-SHA256."""
    return hashlib.pbkdf2_hmac("sha256", master.encode(), nonce, 100_000, dklen=32)


def _keystream(key: bytes, length: int) -> bytes:
    blocks = b""
    i = 0
    while len(blocks) < length:
        blocks += hashlib.sha256(key + i.to_bytes(4, "big")).digest()
        i += 1
    return blocks[:length]


def encrypt(plaintext: str, master_key: str) -> str:
    """Encrypt + authenticate a secret string. Returns a base64 URL-safe token."""
    if not master_key:
        raise ValueError("ARCHINTEL_SECRET_KEY is not set")
    nonce = os.urandom(16)
    key = _derive(master_key, nonce)
    pt = plaintext.encode()
    ct = bytes(a ^ b for a, b in zip(pt, _keystream(key, len(pt)), strict=True))
    mac = hmac.new(key, nonce + ct, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(nonce + mac + ct).decode()


def decrypt(token: str, master_key: str) -> str:
    """Decrypt + verify a token produced by `encrypt`. Raises ValueError on failure."""
    if not master_key:
        raise ValueError("ARCHINTEL_SECRET_KEY is not set")
    raw = base64.urlsafe_b64decode(token)
    if len(raw) < 48:
        raise ValueError("ciphertext too short")
    nonce, mac, ct = raw[:16], raw[16:48], raw[48:]
    key = _derive(master_key, nonce)
    expected = hmac.new(key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, mac):
        raise ValueError("mac_mismatch: ciphertext tampered or wrong key")
    return bytes(a ^ b for a, b in zip(ct, _keystream(key, len(ct)), strict=True)).decode()
