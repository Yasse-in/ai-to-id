"""Arabic / RTL helper tests (inspection only — never normalisation)."""
from __future__ import annotations

from core.arabic import (
    contains_arabic,
    contains_arabic_letters,
    direction_counts,
    first_difference,
    guess_direction,
    normalize_ai_direction,
    resolve_paragraph_direction,
    text_sha_fingerprint,
)


def test_contains_arabic_vs_letters():
    assert contains_arabic("مرحبا")
    assert contains_arabic("١٢٣")  # Arabic-Indic digits are Arabic-script characters
    assert not contains_arabic("Hello 123")
    assert contains_arabic_letters("مرحبا")
    assert not contains_arabic_letters("١٢٣")
    assert not contains_arabic_letters("ـــ")  # tatweel only
    assert not contains_arabic_letters("،؟")
    assert contains_arabic_letters("مُحَمَّد")  # diacritics + letters
    assert contains_arabic_letters("ڕێز")  # Arabic Supplement range


def test_direction_counts_and_guess():
    assert direction_counts("مرحبا") == (5, 0)
    assert direction_counts("Hello") == (0, 5)
    assert direction_counts("مرحبا 123 Hello") == (5, 5)
    assert guess_direction("مرحبا") == "RIGHT_TO_LEFT_DIRECTION"
    assert guess_direction("Hello") == "LEFT_TO_RIGHT_DIRECTION"
    assert guess_direction("مرحبا Hello") == "RIGHT_TO_LEFT_DIRECTION"  # tie -> RTL
    assert guess_direction("مرحبا Hello!") == "RIGHT_TO_LEFT_DIRECTION"
    assert guess_direction("مرحبا Hello World") == "LEFT_TO_RIGHT_DIRECTION"
    assert guess_direction("12345") == "LEFT_TO_RIGHT_DIRECTION"


def test_normalize_ai_direction_values():
    assert normalize_ai_direction("RIGHT_TO_LEFT_DIRECTION") == "RIGHT_TO_LEFT_DIRECTION"
    assert normalize_ai_direction("ParagraphDirectionType.RIGHT_TOLEFT") == "RIGHT_TO_LEFT_DIRECTION"
    assert normalize_ai_direction("LEFT_TO_RIGHT_DIRECTION") == "LEFT_TO_RIGHT_DIRECTION"
    assert normalize_ai_direction("ParagraphDirectionType.LEFT_TOLEFT") == "LEFT_TO_RIGHT_DIRECTION"
    assert normalize_ai_direction("DEFAULT_DIRECTION") is None
    assert normalize_ai_direction("") is None
    assert normalize_ai_direction(None) is None


def test_resolve_paragraph_direction_explicit_and_guessed():
    assert resolve_paragraph_direction("RIGHT_TO_LEFT_DIRECTION", "Hello") == ("RIGHT_TO_LEFT_DIRECTION", False)
    assert resolve_paragraph_direction("LEFT_TO_RIGHT_DIRECTION", "مرحبا") == ("LEFT_TO_RIGHT_DIRECTION", False)
    assert resolve_paragraph_direction(None, "مرحبا") == ("RIGHT_TO_LEFT_DIRECTION", True)
    assert resolve_paragraph_direction("DEFAULT_DIRECTION", "Hello") == ("LEFT_TO_RIGHT_DIRECTION", True)


def test_first_difference_reports_exact_code_point_index():
    assert first_difference("abc", "abc") is None
    assert first_difference("abc", "abd") == 2
    assert first_difference("abc", "ab") == 2
    assert first_difference("ab", "abc") == 2
    # Arabic tatweel/diacritics are distinct characters and must be detected
    assert first_difference("مُحَمَّد", "محمد") == 1
    assert first_difference("تـاريـخ", "تاريخ") == 1


def test_fingerprint_is_exact_and_order_sensitive():
    a = "مُحَمَّد  ـــ 12 34"
    assert text_sha_fingerprint(a) == text_sha_fingerprint(a)
    assert text_sha_fingerprint(a) != text_sha_fingerprint("محمد  ـــ 12 34")
    assert text_sha_fingerprint("abc def") != text_sha_fingerprint("abcdef")
    assert text_sha_fingerprint("abc") != text_sha_fingerprint("abc ")
    assert text_sha_fingerprint("مَرْحَبًا") != text_sha_fingerprint("مرحبا")
