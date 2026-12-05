"""Rule-based parser for Russian cash receipts.

The parser is deliberately conservative: it returns ``None`` for fields it
cannot prove and marks the receipt as ``partial``/``failed`` instead of
inventing values. Item arithmetic is checked and inconsistencies are
reported as warnings, never silently "fixed".
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from utils.money import MONEY_TOKEN, parse_money_token
from utils.text import clean_item_name, letter_count, normalize_text

QTY = r"\d+(?:[.,]\d+)?"
UNIT_WORD = r"(?:шт|кг|г|гр|л|мл|уп|пач|компл)?\.?"

FULL_ITEM_RE = re.compile(
    rf"^\s*(?P<name>.*?)\s*(?P<qty>{QTY})\s*{UNIT_WORD}\s*[xхXХ*×]\s*"
    rf"(?P<unit>{MONEY_TOKEN})\s*(?:[=:]\s*)?(?P<total>{MONEY_TOKEN})\s*(?:руб\.?|₽)?\s*$",
    re.IGNORECASE,
)
QTY_UNIT_RE = re.compile(
    rf"^\s*(?P<name>.*?)\s*(?P<qty>{QTY})\s*{UNIT_WORD}\s*[xхXХ*×]\s*"
    rf"(?P<unit>{MONEY_TOKEN})\s*(?:руб\.?|₽)?\s*$",
    re.IGNORECASE,
)
NAME_TOTAL_RE = re.compile(
    rf"^\s*(?P<name>.*?[A-Za-zА-Яа-яЁё].*?)\s+(?P<total>{MONEY_TOKEN})\s*(?:руб\.?|₽)?\s*$",
    re.IGNORECASE,
)
NUMERIC_ONLY_RE = re.compile(rf"^\s*(?P<total>{MONEY_TOKEN})\s*(?:руб\.?|₽)?\s*$")
DATE_DMY_RE = re.compile(r"\b(\d{2})[./-](\d{2})[./-](\d{2,4})\b")
DATE_YMD_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b")

SERVICE_PATTERNS = (
    r"\bинн\b",
    r"\bкпп\b",
    r"\bогрн(?:ип)?\b",
    r"\bснилс\b",
    r"\bр\s*/\s*с\b",
    r"\bбик\b",
    r"\bбанк\b",
    r"\bкасса\b",
    r"\bкассир\b",
    r"\bсмена\b",
    r"\bчек\b",
    r"\bфд\b",
    r"\bфпд?\b",
    r"\bфн\b",
    r"\bккт\b",
    r"\bэклз\b",
    r"\bсн[оа]\b",
    r"\bофд\b",
    r"\bсайт\b",
    r"www\.",
    r"https?://",
    r"\bтелефон\b",
    r"\bтел\.?\b",
    r"\bадрес\b",
    r"\bqr\b",
    r"\bштрих",
    r"\bподпись\b",
    r"\bэлектронн",
    r"\bналог",
    r"\bндс\b",
    r"\bскидк",
    r"\bподытог\b",
    r"\bпринято\b",
    r"\bполучено\b",
    r"\bвнесено\b",
    r"\bоплачено\b",
    r"\bбонус",
    r"\bоплат[аи]?\s+картой\b",
    r"\bкартой\b",
    r"\bvisa\b",
    r"\bmastercard\b",
    r"\bмир\b",
    r"\bитог",
    r"\bвсего\b",
    r"\bк\s+оплате\b",
    r"\bсумма\b",
    r"\bналичн",
    r"\bбезналич",
    r"\bсдача\b",
    r"\bвозврат\b",
    r"\bприход\b",
    r"\bдокумент\b",
    r"\bфискальн",
    r"\bрегистрац",
    r"\bавторизац",
    r"\bтерминал\b",
    r"\bэмиссия\b",
    r"\bпин\b",
    r"\bэквайринг\b",
    r"\bплатеж",
    r"\bпредоплат",
    r"\bаванс\b",
    r"\bокругл",
    r"\bсистема\s+налогообложения\b",
)
SERVICE_RE = re.compile("|".join(SERVICE_PATTERNS), re.IGNORECASE)

ADDRESS_RE = re.compile(
    r"(\bул\.?\b|\bулица\b|\bпр-?кт\b|\bпроспект\b|\bпереул\b|\bшоссе\b|"
    r"\bд\.\s*\d|\bкв\.\s*\d|\bг\.\s*[А-Яа-я])",
    re.IGNORECASE,
)
URL_RE = re.compile(r"(https?://|www\.|\.ru\b|\.com\b)", re.IGNORECASE)
PHONE_RE = re.compile(r"\+?\d[\d\s()-]{7,}\d")

STORE_KEYWORDS = (
    "пятерочка",
    "пятёрочка",
    "магнит",
    "лента",
    "дикси",
    "перекресток",
    "перекрёсток",
    "ашан",
    "метро",
    "вкусвилл",
    "светофор",
    "фикс прайс",
    "fix price",
    "аптека",
    "ригла",
    "озон",
    "wildberries",
    "яндекс маркет",
    "самокат",
    "магнолия",
    "верный",
    "да!",
    "бристоль",
    "красное белое",
    "табачок",
)
ORG_FORM_RE = re.compile(r"\b(ооо|оао|зао|пао|ао|ип|фгбу|гуп|муп|кооп|тд|тс)\b", re.IGNORECASE)

TOTAL_RULES: tuple[tuple[str, int], ...] = (
    ("итого к оплате", 120),
    ("всего к оплате", 118),
    ("сумма к оплате", 116),
    ("к оплате", 110),
    ("итоговая сумма", 105),
    ("итого", 95),
    ("итог", 95),
    ("всего", 85),
    ("оплачено", 70),
    ("оплата", 60),
    ("сумма", 50),
)
TOTAL_EXCLUDED = (
    "без ндс",
    "ндс",
    "скидк",
    "подытог",
    "округл",
    "сдач",
    "наличн",
    "безналич",
    "бонус",
    "эконом",
    "возврат",
    "предоплат",
    "аванс",
    "товаров",
)
TOTAL_HEADER_RE = re.compile(r"^(?:итого|итог)$", re.IGNORECASE)

# Layout parsing is used when OCR provides bounding boxes. It separates the
# left-hand product-name column from the right-hand money column, so that
# interleaved OCR fragments cannot turn a subtotal into a product.
LAYOUT_NAME_COLUMN = 0.50
LAYOUT_MONEY_COLUMN = 0.55
LAYOUT_FOOTER_RE = re.compile(
    r"^(?:скидк|подытог|итог|округл|наличн|безналич|принято|сдач|сумма\s+ндс)",
    re.IGNORECASE,
)
LAYOUT_ADDRESS_RE = re.compile(
    r"(\bул\.?\b|\bулица\b|\bпр-?кт\b|\bпроспект\b|\bпереул\b|\bшоссе\b|"
    r"\bд\.\s*\d|\bкв\.\s*\d|\bг\.\s*[А-Яа-я])",
    re.IGNORECASE,
)
LAYOUT_HEADER_WORDS = {
    "цена",
    "цена до скидки",
    "скидка",
    "кол-во",
    "количество",
    "наименование",
    "итого",
    "нас",
    "кассовы чек",
    "кассовый чек",
}
UNIT_PRICE_RE = re.compile(rf"(?P<price>{MONEY_TOKEN})\s*\*")
LAYOUT_QTY_RE = re.compile(
    r"(?P<qty>\d+(?:[.,]\d+)?)\s*"
    r"(?:шт|шt|wt|wт|wr|кг|кr|kr|kг|гр|г|kg)\.?",
    re.IGNORECASE,
)


@dataclass(slots=True)
class ParsedItem:
    product_name: str
    quantity: Decimal
    unit_price: int | None
    total_price: int | None

    def to_dict(self) -> dict:
        return {
            "product_name": self.product_name,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "total_price": self.total_price,
        }


@dataclass(slots=True)
class ParsedReceipt:
    store_name: str | None
    purchase_date: date | None
    purchase_time: time | None
    total_amount: int | None
    items: list[ParsedItem] = field(default_factory=list)
    status: str = "failed"
    warnings: list[str] = field(default_factory=list)
    raw_text: str = ""

    @property
    def items_total(self) -> int:
        return sum(item.total_price or 0 for item in self.items)

    def to_dict(self) -> dict:
        return {
            "store_name": self.store_name,
            "purchase_date": self.purchase_date,
            "purchase_time": self.purchase_time,
            "total_amount": self.total_amount,
            "items": [item.to_dict() for item in self.items],
            "status": self.status,
            "warnings": self.warnings,
            "raw_text": self.raw_text,
        }


def _clean_store_name(raw: str) -> str:
    text = re.sub(r"[\"'«»„“”`]", "", raw)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^(магазин|супермаркет|гипермаркет|аптека)\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).strip(" .,;:-")
    return text[:200]


def _is_service_line(line: str) -> bool:
    return bool(SERVICE_RE.search(line))


def _is_address_or_contact(line: str) -> bool:
    return bool(ADDRESS_RE.search(line) or URL_RE.search(line) or PHONE_RE.search(line))


def _extract_date(text: str) -> date | None:
    for match in DATE_YMD_RE.finditer(text):
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            continue
    for match in DATE_DMY_RE.finditer(text):
        day, month, year = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if year < 100:
            year = 2000 + year if year < 70 else 1900 + year
        try:
            return date(year, month, day)
        except ValueError:
            continue
    return None


def _extract_time(text: str) -> time | None:
    for match in TIME_RE.finditer(text):
        hour = int(match.group(1))
        minute = int(match.group(2))
        second = int(match.group(3) or 0)
        try:
            return time(hour, minute, second)
        except ValueError:
            continue
    return None


def _extract_store(lines: list[str]) -> str | None:
    best: tuple[float, int, str] | None = None
    for index, raw in enumerate(lines[:15]):
        line = raw.strip()
        if not line or len(line) > 120:
            continue
        normalized = normalize_text(line)
        if not normalized or _is_address_or_contact(line):
            continue
        if _is_service_line(line) and not ORG_FORM_RE.search(line):
            continue
        if not re.search(r"[A-Za-zА-Яа-яЁё]", line):
            continue
        if letter_count(line) < 3:
            continue

        score = 1.0
        if any(keyword in normalized for keyword in STORE_KEYWORDS):
            score += 6.0
        if ORG_FORM_RE.search(line):
            score += 4.0
        if re.search(r"(магазин|супермаркет|гипермаркет|маркет|лавка|аптека)", normalized):
            score += 2.0
        if line.isupper():
            score += 1.0
        if index == 0:
            score += 1.0
        if len(line) > 70:
            score -= 2.0
        if re.search(r"\d{2}[./-]\d{2}", line):
            score -= 3.0
        if score < 1.5:
            continue
        candidate = (score, -index, _clean_store_name(line))
        if best is None or candidate > best:
            best = candidate
    return best[2] if best else None


def _extract_total(lines: list[str]) -> int | None:
    best: tuple[float, int] | None = None
    best_amount: int | None = None
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            continue
        normalized = normalize_text(line)
        if not normalized:
            continue
        if any(excluded in normalized for excluded in TOTAL_EXCLUDED):
            continue
        # "Итого" is also a column header in the item table. A bare header
        # before any prices is followed by the first item's price, not by the
        # receipt total; ignoring it prevents 89.99 from becoming the total.
        if TOTAL_HEADER_RE.match(normalized) and not any(
            re.search(MONEY_TOKEN, previous) for previous in lines[:index]
        ):
            continue

        priority = 0
        for keyword, weight in TOTAL_RULES:
            if keyword in normalized:
                priority = max(priority, weight)
        if priority == 0:
            continue

        tokens = [parse_money_token(m.group(0)) for m in re.finditer(MONEY_TOKEN, line)]
        amounts = [token for token in tokens if token is not None]
        if not amounts:
            # "ИТОГО" on one line and the amount on the next one.
            for lookahead in range(index + 1, min(index + 3, len(lines))):
                next_line = lines[lookahead].strip()
                if not next_line:
                    continue
                next_tokens = [
                    parse_money_token(m.group(0)) for m in re.finditer(MONEY_TOKEN, next_line)
                ]
                next_amounts = [token for token in next_tokens if token is not None]
                if next_amounts:
                    amounts = next_amounts
                    break
        if not amounts:
            continue

        amount = amounts[-1]
        # Later lines win when the keyword priority is equal.
        score = priority + index / 10_000
        if best is None or score > best[0]:
            best = (score, index)
            best_amount = amount
    return best_amount


def _parse_quantity(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw.replace(",", "."))
    except InvalidOperation:
        return None
    if value <= 0:
        return None
    return value.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _make_item(
    name: str,
    quantity: Decimal,
    unit_price: int | None,
    total_price: int | None,
    warnings: list[str],
) -> ParsedItem | None:
    cleaned = clean_item_name(name)
    if letter_count(cleaned) < 2 or len(cleaned) < 2:
        return None
    if _is_service_line(cleaned) or _is_address_or_contact(cleaned):
        return None

    if unit_price is not None and total_price is None:
        total_price = int((quantity * unit_price).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    elif total_price is not None and unit_price is None:
        unit_price = int(
            (Decimal(total_price) / quantity).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )

    if unit_price is not None and total_price is not None:
        expected = (quantity * unit_price).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        tolerance = max(2, min(50, int(round(total_price * 0.005))))
        if abs(int(expected) - total_price) > tolerance:
            warnings.append(
                f"Арифметика позиции «{cleaned}» не сходится: "
                f"{quantity} × {unit_price / 100:.2f} ≠ {total_price / 100:.2f} ₽."
            )

    return ParsedItem(
        product_name=cleaned,
        quantity=quantity,
        unit_price=unit_price,
        total_price=total_price,
    )


def _layout_money(text: str) -> int | None:
    """Parse a standalone money cell, including OCR's ``14798`` for 147.98."""
    value = text.strip().replace("₽", "").replace("руб.", "").replace("руб", "").strip()
    if re.fullmatch(MONEY_TOKEN, value):
        return parse_money_token(value)
    if re.fullmatch(r"\d{3,6}", value):
        return int(value[:-2]) * 100 + int(value[-2:])
    return None


def _extract_items_from_layout(
    ocr_lines: Sequence[Any],
    store_name: str | None,
    total_amount: int | None,
    warnings: list[str],
) -> list[ParsedItem] | None:
    """Pair left-column product names with right-column item totals.

    Tabular receipts often put the name, discount, unit price, quantity and
    total in separate OCR fragments. The fragments' reading order can
    interleave two neighbouring products, so plain text parsing sometimes
    attaches a price to the wrong name. When OCR exposes bounding boxes,
    names and totals can be collected independently and paired in vertical
    order. The method is deliberately conservative: it returns ``None`` and
    lets the text parser take over when the columns do not line up.
    """
    entries: list[dict[str, Any]] = []
    for line in ocr_lines or []:
        text = str(getattr(line, "text", "") or "").strip()
        box = getattr(line, "box", None)
        if not text or box is None:
            continue
        try:
            x0, y0, x1, y1 = (float(value) for value in box)
        except (TypeError, ValueError):
            continue
        entries.append(
            {
                "text": text,
                "x0": x0,
                "y0": y0,
                "x1": x1,
                "y1": y1,
                "cy": (y0 + y1) / 2,
            }
        )
    if len(entries) < 5:
        return None

    entries.sort(key=lambda entry: (entry["y0"], entry["x0"]))
    page_right = max(entry["x1"] for entry in entries)
    page_bottom = max(entry["y1"] for entry in entries)

    footer_y = page_bottom + 1
    for entry in entries:
        if entry["y0"] <= page_bottom * 0.5:
            continue
        normalized = normalize_text(entry["text"])
        if LAYOUT_FOOTER_RE.match(normalized):
            footer_y = min(footer_y, entry["y0"])

    names: list[str] = []
    for entry in entries:
        if entry["y0"] > footer_y:
            continue
        if entry["x0"] > page_right * LAYOUT_NAME_COLUMN:
            continue
        text = entry["text"]
        cleaned = clean_item_name(text)
        if len(cleaned) < 3 or letter_count(cleaned) < 3:
            continue
        if _is_service_line(text):
            continue
        if (
            LAYOUT_ADDRESS_RE.search(text)
            or URL_RE.search(text)
            or PHONE_RE.search(text)
        ):
            continue
        normalized = normalize_text(text)
        if normalized in LAYOUT_HEADER_WORDS:
            continue
        if store_name and normalized == normalize_text(store_name):
            continue
        if not re.search(r"[A-Za-zА-Яа-яЁё]{3,}", text):
            continue
        if re.fullmatch(r"[\d\s.,:/%*+\-]+", text):
            continue
        names.append(cleaned)

    totals: list[tuple[dict[str, Any], int]] = []
    for entry in entries:
        if entry["y0"] >= footer_y:
            continue
        if entry["x0"] < page_right * LAYOUT_MONEY_COLUMN:
            continue
        if re.search(r"[A-Za-zА-Яа-яЁё]", entry["text"]):
            continue
        amount = _layout_money(entry["text"])
        if amount is None or amount <= 0:
            continue
        totals.append((entry, amount))
    totals.sort(key=lambda pair: (pair[0]["y0"], pair[0]["x0"]))

    if len(names) != len(totals) or len(totals) < 3 or len(names) < 3:
        return None

    unit_lines: list[tuple[dict[str, Any], int]] = []
    for entry in entries:
        match = UNIT_PRICE_RE.search(entry["text"])
        if not match:
            continue
        price = parse_money_token(match.group("price"))
        if price is not None and price > 0:
            unit_lines.append((entry, price))
    if len(unit_lines) < len(totals):
        return None

    qty_lines: list[tuple[dict[str, Any], Decimal]] = []
    for entry in entries:
        match = LAYOUT_QTY_RE.search(normalize_text(entry["text"]))
        if not match:
            continue
        quantity = _parse_quantity(match.group("qty"))
        if quantity is not None:
            qty_lines.append((entry, quantity))

    layout_warnings: list[str] = []
    items: list[ParsedItem] = []
    used_units: set[int] = set()

    for index, (total_entry, total) in enumerate(totals):
        unit_line: dict[str, Any] | None = None
        unit_price: int | None = None
        best_distance: float | None = None
        for candidate, price in unit_lines:
            if id(candidate) in used_units:
                continue
            distance = abs(candidate["cy"] - total_entry["cy"])
            if best_distance is None or distance < best_distance:
                best_distance = distance
                unit_line = candidate
                unit_price = price
        if unit_line is None or unit_price is None or best_distance is None:
            return None
        if best_distance > 30:
            return None
        used_units.add(id(unit_line))

        quantity = Decimal("1")
        quantity_found = False
        match = LAYOUT_QTY_RE.search(normalize_text(unit_line["text"]))
        if match:
            parsed_quantity = _parse_quantity(match.group("qty"))
            if parsed_quantity is not None:
                quantity = parsed_quantity
                quantity_found = True
        if not quantity_found:
            best_distance = None
            best_quantity: Decimal | None = None
            for candidate, value in qty_lines:
                distance = abs(candidate["cy"] - total_entry["cy"])
                if best_distance is None or distance < best_distance:
                    best_distance = distance
                    best_quantity = value
            if (
                best_quantity is not None
                and best_distance is not None
                and best_distance <= 30
            ):
                quantity = best_quantity

        item = _make_item(names[index], quantity, unit_price, total, layout_warnings)
        if item is None:
            return None
        items.append(item)

    items_total = sum(item.total_price or 0 for item in items)
    if items_total <= 0:
        return None
    if total_amount is not None:
        tolerance = max(100, int(round(total_amount * 0.02)))
        if abs(items_total - total_amount) > tolerance:
            return None

    warnings.extend(layout_warnings)
    return items


def _extract_items(lines: list[str], store_name: str | None, warnings: list[str]) -> list[ParsedItem]:
    items: list[ParsedItem] = []
    pending_name: str | None = None
    seen_item_block = False

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        normalized = normalize_text(line)
        if not normalized:
            continue

        # Service lines terminate a pending product name: otherwise the
        # amount on the next line ("ИТОГО\n638,20") could become an item.
        if _is_service_line(line):
            pending_name = None
            continue

        if NUMERIC_ONLY_RE.match(line):
            if pending_name is not None:
                amount = parse_money_token(NUMERIC_ONLY_RE.match(line).group("total"))
                item = _make_item(pending_name, Decimal("1"), None, amount, warnings)
                if item:
                    items.append(item)
                    seen_item_block = True
                pending_name = None
            continue

        match = FULL_ITEM_RE.match(line)
        if match:
            name = match.group("name") or pending_name or ""
            quantity = _parse_quantity(match.group("qty"))
            unit = parse_money_token(match.group("unit"))
            total = parse_money_token(match.group("total"))
            if quantity is not None:
                item = _make_item(name, quantity, unit, total, warnings)
                if item:
                    items.append(item)
                    seen_item_block = True
            pending_name = None
            continue

        match = QTY_UNIT_RE.match(line)
        if match:
            name = match.group("name") or pending_name or ""
            quantity = _parse_quantity(match.group("qty"))
            unit = parse_money_token(match.group("unit"))
            if quantity is not None:
                item = _make_item(name, quantity, unit, None, warnings)
                if item:
                    items.append(item)
                    seen_item_block = True
            pending_name = None
            continue

        match = NAME_TOTAL_RE.match(line)
        if match:
            name = match.group("name") or ""
            total = parse_money_token(match.group("total"))
            if letter_count(name) >= 2:
                item = _make_item(name, Decimal("1"), None, total, warnings)
                if item:
                    items.append(item)
                    seen_item_block = True
                    pending_name = None
                    continue
            pending_name = None
            continue

        # A plain text line may be the first line of a two-line item.
        if (
            letter_count(line) >= 3
            and len(line) <= 160
            and not URL_RE.search(line)
            and not PHONE_RE.search(line)
            and not re.fullmatch(r"[\d\s.,:/%-]+", line)
        ):
            candidate = clean_item_name(line)
            if candidate and (store_name is None or normalize_text(candidate) != normalize_text(store_name)):
                pending_name = candidate

    # Remove exact consecutive duplicates produced by multi-line OCR noise.
    deduplicated: list[ParsedItem] = []
    for item in items:
        if (
            deduplicated
            and deduplicated[-1].product_name == item.product_name
            and deduplicated[-1].total_price == item.total_price
            and deduplicated[-1].quantity == item.quantity
        ):
            continue
        deduplicated.append(item)
    return deduplicated


def parse_receipt(
    text: str,
    store_hint: str | None = None,
    ocr_lines: Sequence[Any] | None = None,
) -> ParsedReceipt:
    """Parse OCR text into a structured receipt.

    ``store_hint`` is not trusted blindly; it is only used to avoid treating
    the store header as a product name. ``ocr_lines`` may contain the original
    OCR fragments with bounding boxes; when present, they are used to pair
    table columns before falling back to plain-text parsing.
    """
    raw_text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in raw_text.split("\n")]
    lines = [line for line in lines if line]

    if not lines:
        return ParsedReceipt(
            store_name=store_hint,
            purchase_date=None,
            purchase_time=None,
            total_amount=None,
            status="failed",
            warnings=["Текст чека пуст."],
            raw_text=raw_text,
        )

    warnings: list[str] = []
    store_name = _extract_store(lines) or store_hint
    purchase_date = _extract_date(raw_text)
    purchase_time = _extract_time(raw_text)
    total_amount = _extract_total(lines)
    items = None
    if ocr_lines:
        items = _extract_items_from_layout(
            ocr_lines, store_name, total_amount, warnings
        )
    if not items:
        items = _extract_items(lines, store_name, warnings)

    if store_name is None:
        warnings.append("Не удалось определить название магазина.")
    if purchase_date is None:
        warnings.append("Не удалось определить дату покупки.")
    if purchase_time is None:
        warnings.append("Время покупки не найдено.")
    if total_amount is None:
        warnings.append("Не удалось определить итоговую сумму.")
    if not items:
        warnings.append("Товарные позиции не распознаны — проверьте чек вручную.")

    items_total = sum(item.total_price or 0 for item in items)
    if total_amount is not None and items and items_total:
        tolerance = max(100, int(round(total_amount * 0.01)))
        if abs(items_total - total_amount) > tolerance:
            warnings.append(
                f"Сумма позиций ({items_total / 100:.2f} ₽) отличается от итога "
                f"({total_amount / 100:.2f} ₽). Возможны скидки или ошибки OCR."
            )

    if total_amount is not None and items:
        status = "ok"
    elif total_amount is not None or items:
        status = "partial"
    else:
        status = "failed"

    return ParsedReceipt(
        store_name=store_name,
        purchase_date=purchase_date,
        purchase_time=purchase_time,
        total_amount=total_amount,
        items=items,
        status=status,
        warnings=warnings,
        raw_text=raw_text,
    )
