"""Arabic / RTL text helpers.

The one inviolable rule: text content is NEVER normalised, reversed, stripped
of diacritics/tatweel, or otherwise altered. These helpers only *inspect* text
to choose paragraph direction and to compare source and imported content.
"""
from __future__ import annotations

import unicodedata

# Arabic, Arabic Supplement, Arabic Extended-A, Arabic Presentation Forms A/B
_ARABIC_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

# Strong RTL letters (excluding digits and neutral punctuation)
_RTL_RANGES = (
    (0x0590, 0x05FF),  # Hebrew
    (0x0600, 0x06FF),  # Arabic (includes Arabic-Indic digits 0660-0669, treated below)
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB1D, 0xFB4F),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)


def _in_ranges(ch: str, ranges) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in ranges)


def contains_arabic(text: str) -> bool:
    """True if the string contains any Arabic-script character (incl. digits)."""
    if not text:
        return False
    return any(_in_ranges(ch, _ARABIC_RANGES) for ch in text)


def contains_arabic_letters(text: str) -> bool:
    """True if the string contains Arabic letters (not just digits/punctuation)."""
    for ch in text or "":
        cp = ord(ch)
        if 0x0660 <= cp <= 0x0669 or 0x06F0 <= cp <= 0x06F9:
            continue  # Arabic-Indic / Extended Arabic-Indic digits are weak
        if 0x060C <= cp <= 0x061B or cp in (0x061F, 0x0640):
            if cp == 0x0640:
                continue  # tatweel is neutral
            continue
        if _in_ranges(ch, _RTL_RANGES) and unicodedata.category(ch).startswith("L"):
            return True
    return False


def direction_counts(text: str) -> tuple[int, int]:
    """Count strong RTL and strong LTR letters in ``text``."""
    rtl = ltr = 0
    for ch in text or "":
        cat = unicodedata.category(ch)
        if not cat.startswith("L"):
            continue
        if _in_ranges(ch, _RTL_RANGES):
            rtl += 1
        else:
            ltr += 1
    return rtl, ltr


def guess_direction(text: str) -> str:
    """Heuristic paragraph direction: ``RIGHT_TO_LEFT_DIRECTION`` or
    ``LEFT_TO_RIGHT_DIRECTION``. Used only when the source gives no direction."""
    rtl, ltr = direction_counts(text)
    if rtl == 0 and ltr == 0:
        return "LEFT_TO_RIGHT_DIRECTION"
    return "RIGHT_TO_LEFT_DIRECTION" if rtl >= ltr else "LEFT_TO_RIGHT_DIRECTION"


def normalize_ai_direction(value: str | None) -> str | None:
    """Normalise an Illustrator ParagraphDirectionType value.

    Returns 'RIGHT_TO_LEFT_DIRECTION', 'LEFT_TO_RIGHT_DIRECTION' or None when
    the source is the default/unknown direction.
    """
    if not value:
        return None
    v = str(value).upper()
    # Both directions contain the words LEFT and RIGHT; match the ordered
    # enum tokens explicitly instead of looking for substrings independently.
    if "RIGHT_TO_LEFT" in v or "RIGHTTOLEFT" in v or "RIGHT_TOLEFT" in v:
        return "RIGHT_TO_LEFT_DIRECTION"
    if "LEFT_TO_RIGHT" in v or "LEFTTORIGHT" in v or "LEFT_TOLEFT" in v:
        return "LEFT_TO_RIGHT_DIRECTION"
    return None


def resolve_paragraph_direction(ai_value: str | None, text: str) -> tuple[str, bool]:
    """Return ``(direction, guessed)``."""
    d = normalize_ai_direction(ai_value)
    if d:
        return d, False
    return guess_direction(text), True


def first_difference(expected: str, actual: str) -> int | None:
    """Index of the first differing code point, or None when identical."""
    if expected == actual:
        return None
    n = min(len(expected), len(actual))
    for i in range(n):
        if expected[i] != actual[i]:
            return i
    return n


def text_sha_fingerprint(text: str) -> str:
    """Order-sensitive, encoding-stable fingerprint of exact code points."""
    import hashlib

    return hashlib.sha256(text.encode("utf-32-le", "surrogatepass")).hexdigest()
