"""Backend-only encryption helpers for provider API keys."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet

from app.config import get_env


def _cipher() -> Fernet:
    secret = get_env("VY_SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("VY_SESSION_SECRET en az 32 karakter olmalı (API anahtarları şifrelenemedi).")
    key = base64.urlsafe_b64encode(
        hashlib.sha256(b"vy-ai-provider-secret-v1:" + secret.encode("utf-8")).digest()
    )
    return Fernet(key)


def encrypt_secret(value: str) -> bytes:
    return _cipher().encrypt(value.strip().encode("utf-8"))


def decrypt_secret(blob: bytes | str | None) -> str:
    if not blob:
        return ""
    raw = blob.encode("utf-8") if isinstance(blob, str) else blob
    return _cipher().decrypt(raw).decode("utf-8")


def mask_secret(value: str) -> str:
    """Return a short non-reversible display hint; never return a full key."""
    value = value.strip()
    if not value:
        return ""
    if len(value) <= 10:
        return "••••" + value[-2:]
    return value[:5] + "••••" + value[-4:]
