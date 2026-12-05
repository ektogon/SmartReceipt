"""Exact money helpers.

Money is stored everywhere in the database and in business logic as an
``int`` number of kopecks. Conversion to ``Decimal`` happens only at the
presentation boundary. This avoids binary floating point rounding errors.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

KOPECKS = Decimal("100")
TWO_PLACES = Decimal("0.01")

# A money token as printed on Russian receipts: "1 234,56", "1234.56",
# "99,90". Thousands may be separated by a regular or non-breaking space.
MONEY_TOKEN = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)[.,]\d{2}"
MONEY_TOKEN_RE = re.compile(MONEY_TOKEN)
MONEY_ANY_RE = re.compile(MONEY_TOKEN)


def _to_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid money value")
    if isinstance(value, (int, float)):
        # str() keeps the user-visible value for floats such as 123.45.
        return Decimal(str(value))
    if isinstance(value, str):
        cleaned = (
            value.replace("\u00a0", "")
            .replace("\u202f", "")
            .replace(" ", "")
            .replace("₽", "")
            .replace("руб.", "")
            .replace("руб", "")
            .replace("RUB", "")
            .replace("rub", "")
            .strip()
        )
        if not cleaned:
            raise ValueError("Empty money value")
        # Russian receipts normally use a comma as the decimal separator.
        if "," in cleaned and "." in cleaned:
            # The rightmost separator wins; the other one groups thousands.
            if cleaned.rfind(",") > cleaned.rfind("."):
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        elif cleaned.count(".") > 1:
            cleaned = cleaned.replace(".", "")
        return Decimal(cleaned)
    raise ValueError(f"Unsupported money value: {value!r}")


def to_kopecks(value: object) -> int:
    """Convert rubles (Decimal/str/int) to integer kopecks.

    Raises ``ValueError`` for malformed or negative values.
    """
    try:
        amount = _to_decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid money value: {value!r}") from exc
    if amount < 0:
        raise ValueError("Money value cannot be negative")
    return int((amount * KOPECKS).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_kopecks_or_none(value: object | None) -> int | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    return to_kopecks(value)


def kopecks_to_decimal(kopecks: int | None) -> Decimal | None:
    if kopecks is None:
        return None
    return (Decimal(kopecks) / KOPECKS).quantize(TWO_PLACES)


def kopecks_to_str(kopecks: int | None) -> str | None:
    value = kopecks_to_decimal(kopecks)
    return None if value is None else f"{value:.2f}"


def format_rubles(kopecks: int | None, symbol: bool = True) -> str:
    """Format kopecks for the Russian UI: ``1 234,56 ₽``."""
    if kopecks is None:
        return "—"
    value = Decimal(kopecks) / KOPECKS
    formatted = f"{value:,.2f}".replace(",", "\u00a0").replace(".", ",")
    return f"{formatted} ₽" if symbol else formatted


def parse_money_token(token: str) -> int | None:
    """Parse a single receipt money token such as ``1 234,56``.

    Returns ``None`` when the token cannot be interpreted. The parser uses
    this instead of ``float`` so item arithmetic stays exact.
    """
    token = token.strip()
    if not token:
        return None
    try:
        return to_kopecks(token)
    except ValueError:
        return None


def money_tokens(line: str) -> list[tuple[int, int, str]]:
    """Return ``(start, end, token)`` for every money-looking token."""
    return [(m.start(), m.end(), m.group(0)) for m in MONEY_ANY_RE.finditer(line)]


def last_money_token(line: str) -> tuple[int, int, str] | None:
    tokens = money_tokens(line)
    return tokens[-1] if tokens else None
