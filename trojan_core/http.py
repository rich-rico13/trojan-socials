"""Tiny standard-library HTTP JSON helper used by the publishing stubs."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class HttpError(RuntimeError):
    def __init__(self, message: str, *, status: int = 0, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


def _error_message(body: Any, raw: str) -> str:
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("detail") or raw
            return str(message)
        if isinstance(error, str) and error:
            return error
        if body.get("detail"):
            return str(body["detail"])
        if body.get("title"):
            return str(body["title"])
    return raw.strip()[:500] or "Unknown HTTP error"


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: Any = None,
    form_body: dict[str, Any] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Send one HTTP request and return parsed JSON (or {} for an empty body)."""
    request_headers = {"Accept": "application/json"}
    request_headers.update(headers or {})
    data: bytes | None = None

    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body, doseq=True).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    request = urllib.request.Request(url, data=data, headers=request_headers, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {}
        except ValueError:
            parsed = raw
        message = _error_message(parsed, raw)
        raise HttpError(f"HTTP {exc.code}: {message}", status=exc.code, body=parsed) from exc
    except urllib.error.URLError as exc:
        raise HttpError(f"Network error: {exc.reason}", status=0, body=None) from exc

    if not raw.strip():
        return {"_status": status}
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {"_status": status, "_raw": raw[:2000]}
    if isinstance(parsed, dict):
        parsed.setdefault("_status", status)
        return parsed
    return {"_status": status, "data": parsed}
