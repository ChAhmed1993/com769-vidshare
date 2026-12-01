"""Input validation. Every value from a client is checked before it is used."""

from __future__ import annotations

import re

from .errors import bad_request

ALLOWED_VIDEO_TYPES = {
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}
_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value: object, *, field: str, min_len: int, max_len: int) -> str:
    if not isinstance(value, str):
        if min_len == 0 and value is None:
            return ""
        raise bad_request(f"'{field}' must be text.")
    text = _CONTROL_RE.sub("", value).strip()
    if len(text) < min_len:
        raise bad_request(f"'{field}' must have at least {min_len} character(s).")
    if len(text) > max_len:
        raise bad_request(f"'{field}' must be {max_len} characters or fewer.")
    return text


def video_id(value: object) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise bad_request("Invalid video id.", code="invalid_id")
    return value


def content_type(value: object) -> str:
    if value not in ALLOWED_VIDEO_TYPES:
        allowed = ", ".join(sorted(ALLOWED_VIDEO_TYPES))
        raise bad_request(f"Unsupported video type. Allowed: {allowed}.", code="unsupported_type")
    return str(value)


def size_bytes(value: object, max_bytes: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise bad_request("'sizeBytes' must be a positive whole number.")
    if value > max_bytes:
        raise bad_request(
            f"Video is too large. The limit is {max_bytes // (1024 * 1024)} MB.", code="too_large"
        )
    return value


def stars(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5:
        raise bad_request("'stars' must be a whole number from 1 to 5.")
    return value


def duration(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 < value <= 600:
        raise bad_request("'durationSec' must be between 0 and 600 seconds.")
    return round(float(value), 1)


def page_limit(value: object, default: int = 12, maximum: int = 24) -> int:
    if value in (None, ""):
        return default
    try:
        number = int(value)  # query strings arrive as text
    except (TypeError, ValueError):
        raise bad_request("'limit' must be a whole number.") from None
    return max(1, min(number, maximum))
