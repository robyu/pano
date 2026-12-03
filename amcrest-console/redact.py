#!/usr/bin/env python3
"""Redaction and sanitization helpers for logs and persisted config.

This module is stdlib only and has no camera/network side effects.
"""

from __future__ import annotations

import json
import re
from typing import Any

SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|secret|token|credential|private|session|cookie)",
    re.IGNORECASE,
)
SENSITIVE_LINE_RE = re.compile(
    r"(?im)^([^=\r\n]*(?:password|passwd|pwd|secret|token|credential|private"
    r"|session|cookie)[^=\r\n]*)=.*$"
)
SENSITIVE_PARAM_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|credential|private|session"
    r"|cookie)(=)[^&\s]+"
)
USERINFO_RE = re.compile(r"://[^/@\s]+@")


def redact_text(text: str) -> str:
    text = SENSITIVE_LINE_RE.sub(r"\1=<redacted>", text)
    text = SENSITIVE_PARAM_RE.sub(r"\1\2<redacted>", text)
    text = USERINFO_RE.sub("://<redacted>@", text)
    return text


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            str(k): ("<redacted>" if SENSITIVE_KEY_RE.search(str(k)) else sanitize(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, tuple):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def loggable(value: Any, limit: int = 1200) -> str:
    """Return a redacted, truncated string safe for protocol logs."""
    try:
        safe = sanitize(value)
        text = json.dumps(safe, sort_keys=True, default=str)
    except (TypeError, ValueError):
        text = repr(value)
    text = redact_text(text)
    if len(text) > limit:
        text = text[:limit] + "... ({} chars)".format(len(text))
    return text
