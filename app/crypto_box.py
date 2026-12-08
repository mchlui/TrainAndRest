"""Authenticated AES-256-GCM encryption for static GitHub Pages payloads.

Uses PBKDF2-HMAC-SHA256 (600,000 iterations) + 96-bit random IV + AES-256-GCM,
producing a compact JSON envelope directly compatible with the browser's native
W3C Web Crypto API (`window.crypto.subtle.decrypt`) with zero external JS libraries.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PBKDF2_ITERATIONS = 600_000
SALT_LEN = 16
IV_LEN = 12


def encrypt_payload(
    payload: dict[str, Any],
    password: str,
    iterations: int = PBKDF2_ITERATIONS,
) -> dict[str, Any]:
    """Encrypt a dashboard JSON dict into an AES-256-GCM envelope."""
    pw = password.strip()
    if not pw:
        raise ValueError("Encryption password must not be empty.")

    salt = os.urandom(SALT_LEN)
    iv = os.urandom(IV_LEN)
    key = hashlib.pbkdf2_hmac(
        "sha256",
        pw.encode("utf-8"),
        salt,
        iterations,
        dklen=32,
    )
    plaintext = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    # AESGCM.encrypt returns ciphertext || 16-byte authentication tag (matches Web Crypto AES-GCM)
    ct_with_tag = AESGCM(key).encrypt(iv, plaintext, None)

    return {
        "encrypted": True,
        "v": 1,
        "kdf": "PBKDF2-SHA256",
        "iter": iterations,
        "alg": "AES-256-GCM",
        "salt": base64.b64encode(salt).decode("ascii"),
        "iv": base64.b64encode(iv).decode("ascii"),
        "ct": base64.b64encode(ct_with_tag).decode("ascii"),
    }


def decrypt_payload(envelope: dict[str, Any], password: str) -> dict[str, Any]:
    """Decrypt an AES-256-GCM envelope back into the original dashboard dict."""
    if not isinstance(envelope, dict) or not envelope.get("encrypted"):
        raise ValueError("Payload is not an encrypted envelope.")

    pw = password.strip()
    if not pw:
        raise ValueError("Decryption password must not be empty.")

    iterations = int(envelope.get("iter") or PBKDF2_ITERATIONS)
    salt = base64.b64decode(envelope["salt"])
    iv = base64.b64decode(envelope["iv"])
    ct_with_tag = base64.b64decode(envelope["ct"])

    key = hashlib.pbkdf2_hmac(
        "sha256",
        pw.encode("utf-8"),
        salt,
        iterations,
        dklen=32,
    )
    plaintext = AESGCM(key).decrypt(iv, ct_with_tag, None)
    return json.loads(plaintext.decode("utf-8"))
