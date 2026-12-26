"""Minimal stdlib HTTP JSON helper and secret redaction for hermes-tg-kit."""

from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

_SECRET_PATTERNS = (
    re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\b(?:gh[pousr]|sk|pk|tok|api|ses|lnk)_[A-Za-z0-9_-]{16,}\b", re.I),
    re.compile(r"\b[0-9a-fA-F]{64}\b"),
)


def redact_secrets(text: str) -> str:
    """Mask Telegram bot tokens, prefixed API secrets, and 64-hex private keys."""
    out = str(text or "")
    for pat in _SECRET_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out


def atomic_write_json(path: Path, data: Any, *, mode: int = 0o600) -> None:
    """Atomically write JSON with restrictive permissions (temp file + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp_{os.getpid()}_{secrets.token_hex(4)}"
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, mode)
    except Exception:
        pass
    os.replace(tmp, path)
    try:
        os.chmod(path, mode)
    except Exception:
        pass


def read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def http_request_json(
    method: str,
    url: str,
    *,
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 15,
) -> Tuple[int, Any, Dict[str, str]]:
    """Perform a bounded HTTP JSON request returning (status_code, decoded_body, lower_headers)."""
    req_headers = {"User-Agent": "hermes-tg-kit/1.0"}
    if headers:
        req_headers.update(headers)
    data: Optional[bytes] = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            try:
                return int(resp.status), json.loads(raw), hdrs
            except ValueError:
                return int(resp.status), {"raw": raw[:400]}, hdrs
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        try:
            return int(exc.code), json.loads(raw), hdrs
        except ValueError:
            return int(exc.code), {"raw": raw[:400]}, hdrs
    except Exception as exc:
        return 0, {"error": redact_secrets(str(exc)[:200])}, {}
