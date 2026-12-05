from __future__ import annotations

from datetime import date, time
from decimal import Decimal

from ml.ocr import OCRLine
from ml.receipt_parser import parse_receipt

SAMPLE = """ООО "ПЯТЁРОЧКА"
ИНН 7701234567
г. Москва, ул. Ленина, д. 10
КАССА 001
12.03.2024 14:35
1. ХЛЕБ БОРОДИНСКИЙ
1 x 59,90 = 59,90
2. МОЛОКО 3,2% 1Л
2 x 89,90 = 179,80
3. СЫР РОССИЙСКИЙ 200Г
1 x 249,00 = 249,00
4. СРЕДСТВО ДЛЯ ПОСУДЫ
1 x 149,50 = 149,50
ИТОГО
638,20
НАЛИЧНЫМИ 700,00
СДАЧА 61,80
"""


def test_full_sample_receipt() -> None:
    parsed = parse_receipt(SAMPLE)

    assert parsed.store_name == "ООО ПЯТЁРОЧКА"
    assert parsed.purchase_date == date(2024, 3, 12)
    assert parsed.purchase_time == time(14, 35)
    assert parsed.total_amount == 63820
    assert parsed.status == "ok"
    assert len(parsed.items) == 4

    bread = parsed.items[0]
    assert bread.product_name == "ХЛЕБ БОРОДИНСКИЙ"
    assert bread.quantity == Decimal("1.000")
    assert bread.unit_price == 5990
    assert bread.total_price == 5990

    milk = parsed.items[1]
    assert milk.quantity == Decimal("2.000")
    assert milk.unit_price == 8990
    assert milk.total_price == 17980


def test_multiline_item_and_weight_quantity() -> None:
    text = """ЛЕНТА
05.05.2024 10:00
Яблоки Голден
0,415 кг x 199,90 = 82,96
К ОПЛАТЕ 82,96
"""
    parsed = parse_receipt(text)

    assert parsed.total_amount == 8296
    assert len(parsed.items) == 1
    item = parsed.items[0]
    assert item.product_name == "Яблоки Голден"
    assert item.quantity == Decimal("0.415")
    assert item.unit_price == 19990
    assert item.total_price == 8296


def test_name_and_total_single_line() -> None:
    text = """ПЯТЕРОЧКА
01.02.2024
Хлеб Бородинский 59,90
Молоко 1л 89,90
ИТОГО 149,80
"""
    parsed = parse_receipt(text)

    assert [item.product_name for item in parsed.items] == [
        "Хлеб Бородинский",
        "Молоко 1л",
    ]
    assert parsed.total_amount == 14980
    assert parsed.status == "ok"


def test_total_keyword_priority_and_service_lines_ignored() -> None:
    text = """МАГНИТ
01.01.2024
Товар 500,00
ИТОГО 500,00
СКИДКА 50,00
К ОПЛАТЕ 450,00
СДАЧА 50,00
"""
    parsed = parse_receipt(text)

    assert parsed.total_amount == 45000
    assert [item.product_name for item in parsed.items] == ["Товар"]


def test_itogo_table_header_is_not_total_and_service_totals_are_not_items() -> None:
    """A receipt may have an "Итого" column header above the first item.

    The real total is the later "ИТОГ" line. "ПОДЫТОГ" (subtotal) and
    "ПРИНЯТО" (cash tendered) are service lines, not products.
    """
    text = """ПЯТЁРОЧКА
Цена до скидки
Итого
89,99
20%
89,99*
1 шт.
Хлеб Дарницкий
159,98
ПОДЫТОГ:
3436,75
Округление:
0,75
ИТОГ:
3436,00
НАЛИЧНЫМИ
3436,00
ПРИНЯТО:
5000,00
Сдача:
1564,00
"""
    parsed = parse_receipt(text)

    assert parsed.total_amount == 343600
    names = [item.product_name for item in parsed.items]
    assert "Хлеб Дарницкий" in names
    assert all("подытог" not in name.lower() for name in names)
    assert all("принято" not in name.lower() for name in names)
    assert parsed.items_total == 15998


def test_total_header_alone_is_not_used_as_total() -> None:
    parsed = parse_receipt(
        """ПЯТЁРОЧКА
Итого
89,99
Хлеб 159,98
"""
    )

    assert parsed.total_amount is None
    assert parsed.status == "partial"
    assert "Не удалось определить итоговую сумму." in parsed.warnings


def test_thousand_separator_and_currency_symbol() -> None:
    text = """МАГНИТ
01.01.2024
Телевизор 1 234,56 ₽
ИТОГО 1 234,56 ₽
"""
    parsed = parse_receipt(text)

    assert parsed.total_amount == 123456
    assert parsed.items[0].total_price == 123456


def test_invalid_date_is_not_invented() -> None:
    parsed = parse_receipt("МАГНИТ\n31.02.2024\nХлеб 45,00\nИТОГО 45,00")
    assert parsed.purchase_date is None
    assert "Не удалось определить дату покупки." in parsed.warnings


def test_missing_total_returns_partial() -> None:
    parsed = parse_receipt("МАГНИТ\n01.01.2024\nХлеб 45,00")
    assert parsed.total_amount is None
    assert parsed.status == "partial"
    assert len(parsed.items) == 1
    assert "Не удалось определить итоговую сумму." in parsed.warnings


def test_arithmetic_mismatch_produces_warning() -> None:
    parsed = parse_receipt("МАГНИТ\n01.01.2024\nСыр 2 x 100,00 = 250,00\nИТОГО 250,00")
    assert parsed.total_amount == 25000
    assert parsed.items[0].total_price == 25000
    assert any("не сходится" in warning for warning in parsed.warnings)


def test_service_lines_are_not_products() -> None:
    parsed = parse_receipt(
        """ООО РОМАШКА
ИНН 7701234567
КПП 770101001
QR-код 1234567890
НАЛИЧНЫМИ 700,00
СДАЧА 61,80
НДС 20% 100,00
"""
    )
    assert parsed.items == []
    assert parsed.status == "failed"


def test_empty_text_fails_gracefully() -> None:
    parsed = parse_receipt("")
    assert parsed.status == "failed"
    assert parsed.total_amount is None
    assert parsed.items == []
    assert parsed.warnings


def test_store_header_not_used_as_product() -> None:
    parsed = parse_receipt(
        """ООО "РОМАШКА"
01.01.2024
Хлеб 45,00
ИТОГО 45,00
"""
    )
    assert parsed.store_name == "ООО РОМАШКА"
    assert [item.product_name for item in parsed.items] == ["Хлеб"]


def _layout_line(text: str, x0: float, y0: float, width: float = 100) -> OCRLine:
    return OCRLine(text, 0.95, (x0, y0, x0 + width, y0 + 15))


def test_layout_boxes_pair_names_with_right_column_totals() -> None:
    """Names and money columns are paired independently of OCR line order.

    This reproduces a real Пятёрочка receipt where the name, discounted
    price, quantity and total are separate fragments and neighbouring items
    interleave in reading order. The total ``14798`` also has no decimal
    separator because of OCR.
    """
    layout: list[OCRLine] = []
    rows = [
        ("FRESH Апельсиновый сок", "89.99", "89.99*", "1WT.", "89.99"),
        ("К.Ц. Масло подсолнечное", "28.99", "28.99*", "1WT.", "28.99"),
        ("СЕЛЯН. Масло сливочное", "73.99", "73.99*", "2WT.", "14798"),
        ("MAKFA Макароны", "65.99", "65.99* 0.795 Kr", "", "52.46"),
        ("Бедро свиное", "259.90", "259.90* 2.034 Kг", "", "528.64"),
    ]
    y = 100
    for name, price_before, unit_price, quantity, total in rows:
        layout.append(_layout_line(name, 10, y, width=220))
        layout.append(_layout_line(price_before, 70, y - 3))
        layout.append(_layout_line(unit_price, 260, y))
        if quantity:
            layout.append(_layout_line(quantity, 340, y))
        layout.append(_layout_line(total, 410, y, width=40))
        y += 60

    layout.append(_layout_line("ПОДЫТОГ:", 10, y, width=80))
    layout.append(_layout_line("848.06", 410, y, width=40))
    layout.append(_layout_line("ИТОГ:", 10, y + 20, width=60))
    layout.append(_layout_line("848.06", 410, y + 20, width=40))
    layout.append(_layout_line("ПРИНЯТО:", 10, y + 40, width=70))
    layout.append(_layout_line("1000.00", 410, y + 40, width=50))

    text = "\n".join(
        line.text for line in sorted(layout, key=lambda line: (line.box[1], line.box[0]))
    )
    parsed = parse_receipt(text, ocr_lines=layout)

    assert parsed.total_amount == 84806
    assert parsed.items_total == 84806
    assert [item.product_name for item in parsed.items] == [
        "FRESH Апельсиновый сок",
        "К.Ц. Масло подсолнечное",
        "СЕЛЯН. Масло сливочное",
        "MAKFA Макароны",
        "Бедро свиное",
    ]
    assert [item.total_price for item in parsed.items] == [
        8999,
        2899,
        14798,
        5246,
        52864,
    ]
    names = [item.product_name.lower() for item in parsed.items]
    assert all("подытог" not in name for name in names)
    assert all("принято" not in name for name in names)
    assert not any("Сумма позиций" in warning for warning in parsed.warnings)
