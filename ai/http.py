"""Small stdlib HTTP layer shared by provider adapters."""

from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Iterable


class ProviderError(RuntimeError):
    """Raised for a provider/configuration/network failure."""


def _redact(text: str, secrets_to_hide: Iterable[str]) -> str:
    for value in secrets_to_hide:
        if value:
            text = text.replace(value, "***")
    return text[:1200]


def request_json(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    timeout: int = 90,
    retries: int = 2,
    retry_statuses: tuple[int, ...] = (408, 429, 500, 502, 503, 504),
    secret_values: Iterable[str] = (),
) -> dict[str, Any]:
    """Make a JSON request with bounded retries and key-safe error messages."""
    hdrs = dict(headers or {})
    last_error = ""
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, data=body, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read().decode("utf-8", errors="replace")
            if not payload.strip():
                return {}
            parsed = json.loads(payload)
            if not isinstance(parsed, dict):
                raise ProviderError("Beklenmeyen JSON yanıtı (nesne değil).")
            return parsed
        except urllib.error.HTTPError as exc:
            detail = _redact(exc.read(1500).decode("utf-8", errors="replace"), secret_values)
            last_error = f"HTTP {exc.code}: {detail or exc.reason}"
            if exc.code not in retry_statuses or attempt >= retries:
                raise ProviderError(last_error) from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = _redact(str(exc), secret_values)
            if attempt >= retries:
                raise ProviderError(f"Bağlantı/yanıt hatası: {last_error}") from exc
        time.sleep(0.6 * (2 ** attempt))
    raise ProviderError(last_error or "Bilinmeyen AI sağlayıcı hatası")


def multipart_body(
    fields: dict[str, str | list[str]],
    file_path: Path,
    *,
    file_field: str = "file",
    mime_type: str = "application/octet-stream",
) -> tuple[bytes, str]:
    """Encode one binary file plus text fields as multipart/form-data."""
    boundary = "----VYAI" + secrets.token_hex(16)
    lines: list[bytes] = []
    for name, raw_value in fields.items():
        values = raw_value if isinstance(raw_value, list) else [raw_value]
        for value in values:
            lines.extend([
                f"--{boundary}\r\n".encode(),
                f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                f"{value}\r\n".encode("utf-8"),
            ])
    lines.extend([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'.encode(),
        f"Content-Type: {mime_type}\r\n\r\n".encode(),
        file_path.read_bytes(),
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])
    return b"".join(lines), f"multipart/form-data; boundary={boundary}"
