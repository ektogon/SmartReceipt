"""Text normalisation used by the parser, categoriser and price tracker."""

from __future__ import annotations

import re
import unicodedata

# Latin characters that frequently appear in OCR output instead of Cyrillic.
_HOMOGLYPHS = str.maketrans(
    {
        "a": "а",
        "b": "в",
        "c": "с",
        "e": "е",
        "h": "н",
        "k": "к",
        "m": "м",
        "o": "о",
        "p": "р",
        "t": "т",
        "x": "х",
        "y": "у",
        "A": "А",
        "B": "В",
        "C": "С",
        "E": "Е",
        "H": "Н",
        "K": "К",
        "M": "М",
        "O": "О",
        "P": "Р",
        "T": "Т",
        "X": "Х",
        "Y": "У",
    }
)

_PUNCT_RE = re.compile(r"[^\w\s%.,+-]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_LEADING_INDEX_RE = re.compile(r"^\s*(?:\d{1,4}[.)]|[*•·\-–—]+)\s*")
_TRAILING_UNIT_RE = re.compile(
    r"\s+(?:шт\.?|кг\.?|гр?\.?|л\.?|мл\.?|уп\.?|пач\.?|компл\.?|наб\.?)\s*$",
    re.IGNORECASE,
)
_QUOTES_RE = re.compile(r"[\"'«»„“”`]")


def normalize_text(value: str) -> str:
    """Lowercase, unify Cyrillic/Latin look-alikes and strip punctuation."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    text = text.translate(_HOMOGLYPHS).lower().replace("ё", "е")
    text = _QUOTES_RE.sub(" ", text)
    text = _PUNCT_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def normalize_product_name(value: str) -> str:
    """Canonical product key for price history and duplicate comparison.

    Keeps digits because package size and fat content distinguish products
    (``молоко 2.5`` vs ``молоко 3.2``). Removes position numbers, units and
    punctuation only. We intentionally do not stem words: approximate
    matching is a separate, explicit operation.
    """
    if not value:
        return ""
    text = normalize_text(value)
    text = _LEADING_INDEX_RE.sub("", text)
    text = _TRAILING_UNIT_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .,-")
    return text


def clean_item_name(value: str) -> str:
    """Light cosmetic cleanup for a product name shown in the UI."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKC", value)
    text = _QUOTES_RE.sub("", text)
    text = _LEADING_INDEX_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" .,;:-")
    return text


def letter_count(value: str) -> int:
    return sum(1 for ch in value if ch.isalpha())


def looks_like_letters(value: str, minimum: int = 2) -> bool:
    return letter_count(value) >= minimum


def token_set(value: str) -> set[str]:
    return {token for token in normalize_text(value).split() if len(token) > 1}


def jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    return len(left & right) / len(left | right)


def similarity(left: str, right: str) -> float:
    """Similarity ratio in ``[0, 1]`` for two product names."""
    from difflib import SequenceMatcher

    a = normalize_product_name(left)
    b = normalize_product_name(right)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()
