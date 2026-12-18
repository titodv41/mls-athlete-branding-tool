"""Strict value parsing for imports and API responses.

Principles: never coerce IDs to numbers; never turn a missing count into zero; never guess
a timezone; reject rather than repair values that look corrupted (e.g. Excel scientific notation).
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

MISSING_TOKENS = {"", "na", "n/a", "nan", "none", "null", "-", "—"}
SCI_NOTATION = re.compile(r"^[+-]?\d+(\.\d+)?[eE][+-]?\d+$")
SHORTCODE_RE = re.compile(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)")
HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


class ParseError(ValueError):
    pass


def is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:  # NaN
        return True
    return str(value).strip().lower() in MISSING_TOKENS


def clean_str(value) -> str | None:
    return None if is_missing(value) else str(value).strip()


def parse_id(value) -> str | None:
    """IDs are opaque text. Reject floats / scientific notation, which mean the source
    spreadsheet already corrupted the identifier (precision is irrecoverable)."""
    if is_missing(value):
        return None
    if isinstance(value, float):
        raise ParseError(f"ID arrived as a float ({value!r}); precision may be lost. Re-export the source with IDs as text.")
    if isinstance(value, int) and not isinstance(value, bool) and len(str(abs(value))) > 15:
        raise ParseError(f"ID {value} was stored as a number with >15 digits; spreadsheets keep only 15 significant "
                         "digits, so it may be corrupted. Re-export with IDs formatted as text.")
    s = str(value).strip()
    if SCI_NOTATION.match(s):
        raise ParseError(f"ID {s!r} is in scientific notation (spreadsheet corruption). Re-export with IDs formatted as text.")
    if re.fullmatch(r"\d+\.0", s):
        raise ParseError(f"ID {s!r} looks like a number converted to float. Re-export with IDs formatted as text.")
    return s


def parse_count(value) -> tuple[int | None, str | None]:
    """Return (count, missing_reason). Zero is a real observation; blank is missing."""
    if is_missing(value):
        return None, "missing_in_source"
    if isinstance(value, bool):
        raise ParseError(f"count {value!r} is boolean")
    if isinstance(value, int):
        n = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise ParseError(f"count {value!r} is not an integer")
        n = int(value)
    else:
        s = str(value).strip().replace(",", "").replace("\u00a0", "").replace(" ", "")
        if re.fullmatch(r"\d+(\.0+)?", s):
            n = int(float(s)) if "." in s else int(s)
        else:
            # Abbreviated counts like "1.2K" are rounded displays, not observations.
            raise ParseError(f"count {value!r} is not an exact non-negative integer (abbreviated values such as '1.2K' are rejected)")
    if n < 0:
        raise ParseError(f"count {value!r} is negative")
    return n, None


def parse_timestamp(value, source_tz: str | None = None) -> datetime | None:
    """Parse to an aware UTC datetime. Naive values require an explicit source timezone."""
    if is_missing(value):
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        m = re.match(r"^(.*[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)([+-]\d{2})(\d{2})$", s)
        if m:  # Graph API style +0000
            s = f"{m.group(1)}{m.group(2)}:{m.group(3)}"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError as exc:
            raise ParseError(f"timestamp {value!r} is not ISO-8601") from exc
    if dt.tzinfo is None:
        if not source_tz:
            raise ParseError(f"timestamp {value!r} has no timezone; specify the source timezone for this import")
        tz = timezone.utc if source_tz.upper() == "UTC" else ZoneInfo(source_tz)
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def parse_date(value) -> date | None:
    if is_missing(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}( 00:00:00)?", s):
        return date.fromisoformat(s[:10])
    raise ParseError(f"date {value!r} must be ISO YYYY-MM-DD (ambiguous formats like 03/01/2005 are rejected)")


def parse_handle(value) -> str | None:
    if is_missing(value):
        return None
    s = str(value).strip().lstrip("@").lower()
    if not HANDLE_RE.match(s):
        raise ParseError(f"handle {value!r} is not a valid Instagram username")
    return s


def shortcode_from_permalink(permalink: str | None) -> str | None:
    if not permalink:
        return None
    m = SHORTCODE_RE.search(permalink)
    return m.group(1) if m else None


def canonical_key(provider: str, provider_post_id: str | None, permalink: str | None) -> str:
    """Stable cross-provider key: the Instagram shortcode when a permalink is known,
    otherwise provider-scoped ID. Cross-provider dedup therefore requires permalinks."""
    sc = shortcode_from_permalink(permalink)
    if sc:
        return f"instagram:{sc}"
    if provider_post_id:
        return f"{provider}:{provider_post_id}"
    raise ParseError("post needs a permalink or a provider post ID")


FORMAT_MAP = {
    "image": "photo", "photo": "photo",
    "carousel_album": "carousel", "carousel": "carousel", "album": "carousel",
    "reel": "reel", "reels": "reel",
    "video": "video",
}


def normalize_format(media_type: str | None, media_product_type: str | None = None) -> str:
    mpt = (media_product_type or "").strip().lower()
    mt = (media_type or "").strip().lower()
    if mpt in {"reels", "reel"}:
        return "reel"
    if mpt == "story":
        return "story"   # out of scope; caller excludes
    if mt in FORMAT_MAP:
        return FORMAT_MAP[mt]
    return "unknown" if not mt else "other"
