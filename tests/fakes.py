"""Deterministic test doubles.

The production application uses PaddleOCR. Tests must run without the ML
stack, so they inject this stub instead of importing PaddleOCR.
"""

from __future__ import annotations

from typing import Any

from PIL import Image

from ml.ocr import OCRLine


class StubOCRBackend:
    """Return a fixed synthetic receipt without any ML dependency."""

    name = "stub"

    SAMPLE_TEXT = """ООО "ПЯТЁРОЧКА"
ИНН 7701234567
Магазин по адресу: г. Москва, ул. Ленина, д. 10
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

    def __init__(self, text: str | None = None, confidence: float = 0.96) -> None:
        self.text = text if text is not None else self.SAMPLE_TEXT
        self.confidence = confidence

    def recognize(self, image: Image.Image) -> tuple[list[OCRLine], dict[str, Any]]:
        lines = [
            OCRLine(line.strip(), self.confidence)
            for line in self.text.splitlines()
            if line.strip()
        ]
        return lines, {"stub": True, "line_count": len(lines)}
