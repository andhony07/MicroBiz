"""CSV formula injection (CWE-1236) sanitization for untrusted textual export fields."""

from typing import Optional

DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Optional[str]) -> str:
    """Neutralize spreadsheet formula payloads in untrusted text cells while preserving ordinary text.

    Should ONLY be called on textual fields, never on numeric/monetary fields.
    """
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    stripped = text.lstrip(" \t\r\n\x00\x0b\x0c")
    if text[0] in DANGEROUS_PREFIXES or (stripped and stripped[0] in ("=", "+", "-", "@")):
        return "'" + text
    return text
