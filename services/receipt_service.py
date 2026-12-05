"""Receipt workflow: upload → OCR → parse → categorise → duplicate check → save."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from sqlalchemy.orm import Session

from config import Settings
from database.models import Receipt, ReceiptItem
from database.repository import ReceiptFilters, ReceiptRepository
from ml.categorizer import Categorizer, normalize_category
from ml.duplicate_detector import DuplicateCandidate, find_duplicates, has_exact_duplicate
from ml.ocr import OCRError, OCRResult, OCRService
from ml.receipt_parser import ParsedItem, ParsedReceipt, parse_receipt
from utils.money import to_kopecks, to_kopecks_or_none
from utils.text import normalize_product_name

HASH_RE = re.compile(r"^[a-f0-9]{64}$")


class ReceiptNotFoundError(LookupError):
    pass


class ReceiptValidationError(ValueError):
    pass


@dataclass(slots=True)
class DraftItem:
    product_name: str
    quantity: Decimal
    unit_price: int | None
    total_price: int | None
    category: str
    category_confidence: float | None


@dataclass(slots=True)
class UploadResult:
    parsed: ParsedReceipt
    ocr: OCRResult
    items: list[DraftItem]
    duplicates: list[DuplicateCandidate]
    image_path: str | None
    image_hash: str
    original_filename: str


def _safe_filename(filename: str | None) -> str:
    name = Path(filename or "receipt").name
    return name[:255] or "receipt"


class ReceiptService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        ocr: OCRService,
        categorizer: Categorizer,
    ) -> None:
        self.session = session
        self.settings = settings
        self.ocr = ocr
        self.categorizer = categorizer
        self.repository = ReceiptRepository(session)

    # ------------------------------------------------------------------ upload
    def process_upload(
        self,
        data: bytes,
        filename: str | None,
        store_hint: str | None = None,
    ) -> UploadResult:
        ocr_result = self.ocr.recognize(data)
        image_hash = ocr_result.image_hash or hashlib.sha256(data).hexdigest()
        extension = "jpg" if ocr_result.image_format == "JPEG" else "png"
        image_path = self._store_image(data, image_hash, extension)

        parsed = parse_receipt(
            ocr_result.text, store_hint=store_hint, ocr_lines=ocr_result.lines
        )
        items = [self._categorize_parsed_item(item) for item in parsed.items]
        duplicates = find_duplicates(
            self.session,
            image_hash=image_hash,
            store_name=parsed.store_name,
            purchase_date=parsed.purchase_date,
            total_amount=parsed.total_amount,
            item_names=[item.product_name for item in parsed.items],
        )
        return UploadResult(
            parsed=parsed,
            ocr=ocr_result,
            items=items,
            duplicates=duplicates,
            image_path=image_path,
            image_hash=image_hash,
            original_filename=_safe_filename(filename),
        )

    def _store_image(self, data: bytes, image_hash: str, extension: str) -> str:
        self.settings.ensure_directories()
        relative = f"uploads/{image_hash}.{extension}"
        target = self.settings.data_dir / relative
        if not target.exists():
            temporary = target.with_suffix(target.suffix + ".tmp")
            temporary.write_bytes(data)
            temporary.replace(target)
        return relative

    def _resolve_image_path(self, relative_path: str) -> Path:
        base = self.settings.data_dir.resolve()
        path = (base / relative_path).resolve()
        if not path.is_relative_to(base):
            raise ReceiptValidationError("Некорректный путь к изображению.")
        return path

    # ------------------------------------------------------------------- items
    def _categorize_parsed_item(self, item: ParsedItem) -> DraftItem:
        result = self.categorizer.categorize(item.product_name)
        return DraftItem(
            product_name=item.product_name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            total_price=item.total_price,
            category=result.category,
            category_confidence=result.confidence,
        )

    def _build_item(self, raw: dict) -> ReceiptItem:
        name = str(raw.get("product_name") or "").strip()
        if not name:
            raise ReceiptValidationError("Название товара не может быть пустым.")
        if len(name) > 300:
            raise ReceiptValidationError("Название товара слишком длинное (максимум 300 символов).")

        try:
            quantity = Decimal(str(raw.get("quantity", 1)))
        except (InvalidOperation, ValueError) as exc:
            raise ReceiptValidationError(f"Некорректное количество для «{name}».") from exc
        if quantity <= 0:
            raise ReceiptValidationError(f"Количество для «{name}» должно быть больше нуля.")
        quantity = quantity.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)

        try:
            unit_price = to_kopecks_or_none(raw.get("unit_price"))
            total_price = to_kopecks_or_none(raw.get("total_price"))
        except ValueError as exc:
            raise ReceiptValidationError(f"Некорректная цена для «{name}».") from exc

        if total_price is None and unit_price is not None:
            total_price = int((quantity * unit_price).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if unit_price is None and total_price is not None:
            unit_price = int(
                (Decimal(total_price) / quantity).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
            )

        category_raw = raw.get("category")
        confidence_raw = raw.get("category_confidence")
        if category_raw:
            category = normalize_category(str(category_raw))
            try:
                confidence = float(confidence_raw) if confidence_raw is not None else None
            except (TypeError, ValueError):
                confidence = None
        else:
            result = self.categorizer.categorize(name)
            category = result.category
            confidence = result.confidence

        return ReceiptItem(
            product_name=name,
            normalized_name=normalize_product_name(name),
            quantity=quantity,
            unit_price=unit_price,
            total_price=total_price,
            category=category,
            category_confidence=confidence,
        )

    # -------------------------------------------------------------------- CRUD
    def get(self, receipt_id: int) -> Receipt:
        receipt = self.repository.get(receipt_id)
        if receipt is None:
            raise ReceiptNotFoundError(f"Чек #{receipt_id} не найден.")
        return receipt

    def list(self, filters: ReceiptFilters) -> tuple[list[Receipt], int]:
        return self.repository.list(filters)

    def save(self, payload: dict) -> Receipt:
        items_raw = payload.get("items") or []
        if not items_raw and payload.get("total_amount") is None:
            raise ReceiptValidationError(
                "Чек должен содержать хотя бы одну позицию или итоговую сумму."
            )
        items = [self._build_item(item) for item in items_raw]

        total_amount = to_kopecks_or_none(payload.get("total_amount"))
        if total_amount is None and items:
            total_amount = sum(item.total_price or 0 for item in items)

        image_hash = payload.get("image_hash")
        image_path = None
        if image_hash:
            if not HASH_RE.match(str(image_hash)):
                raise ReceiptValidationError("Некорректный хеш изображения.")
            image_path = self._find_stored_image(str(image_hash))

        receipt = Receipt(
            store_name=(payload.get("store_name") or None),
            purchase_date=payload.get("purchase_date"),
            purchase_time=payload.get("purchase_time"),
            total_amount=total_amount,
            currency=(payload.get("currency") or "RUB").upper()[:3],
            image_hash=str(image_hash) if image_hash else None,
            image_path=image_path,
            original_filename=_safe_filename(payload.get("original_filename")),
            raw_ocr_text=payload.get("raw_ocr_text"),
            ocr_confidence=payload.get("ocr_confidence"),
            parse_status=payload.get("parse_status") or "ok",
        )
        self.repository.add(receipt, items)
        return receipt

    def update(self, receipt_id: int, payload: dict) -> Receipt:
        receipt = self.get(receipt_id)
        fields: dict = {}

        if "store_name" in payload:
            fields["store_name"] = payload.get("store_name") or None
        if "purchase_date" in payload:
            fields["purchase_date"] = payload.get("purchase_date")
        if "purchase_time" in payload:
            fields["purchase_time"] = payload.get("purchase_time")
        if "total_amount" in payload:
            fields["total_amount"] = to_kopecks_or_none(payload.get("total_amount"))
        if "currency" in payload and payload.get("currency"):
            fields["currency"] = str(payload["currency"]).upper()[:3]
        if "raw_ocr_text" in payload:
            fields["raw_ocr_text"] = payload.get("raw_ocr_text")
        if "ocr_confidence" in payload:
            fields["ocr_confidence"] = payload.get("ocr_confidence")
        if "parse_status" in payload and payload.get("parse_status"):
            fields["parse_status"] = payload["parse_status"]

        items = None
        if "items" in payload:
            items = [self._build_item(item) for item in (payload.get("items") or [])]
            if not items and fields.get("total_amount", receipt.total_amount) is None:
                raise ReceiptValidationError(
                    "Чек должен содержать хотя бы одну позицию или итоговую сумму."
                )

        return self.repository.update(receipt, fields, items)

    def delete(self, receipt_id: int) -> None:
        receipt = self.get(receipt_id)
        image_hash = receipt.image_hash
        image_path = receipt.image_path
        self.repository.delete(receipt)
        self.session.flush()
        if image_hash and image_path and not self.repository.find_by_hash(image_hash):
            try:
                self._resolve_image_path(image_path).unlink(missing_ok=True)
            except (OSError, ReceiptValidationError):
                # The database record is gone; a leftover file is not fatal.
                pass

    # --------------------------------------------------------------- reprocess
    def reprocess(self, receipt_id: int) -> Receipt:
        receipt = self.get(receipt_id)
        if not receipt.image_path:
            raise ReceiptValidationError(
                "Для этого чека не сохранено изображение — повторное распознавание невозможно."
            )
        path = self._resolve_image_path(receipt.image_path)
        if not path.exists():
            raise ReceiptValidationError("Файл изображения не найден на диске.")

        data = path.read_bytes()
        ocr_result = self.ocr.recognize(data)
        parsed = parse_receipt(
            ocr_result.text,
            store_hint=receipt.store_name,
            ocr_lines=ocr_result.lines,
        )
        items = [
            self._build_item(
                {
                    "product_name": item.product_name,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "total_price": item.total_price,
                }
            )
            for item in parsed.items
        ]

        fields = {
            "store_name": parsed.store_name,
            "purchase_date": parsed.purchase_date,
            "purchase_time": parsed.purchase_time,
            "total_amount": parsed.total_amount,
            "raw_ocr_text": ocr_result.text,
            "ocr_confidence": ocr_result.confidence,
            "parse_status": parsed.status,
        }
        self.repository.update(receipt, fields, items)
        return receipt

    # ---------------------------------------------------------------- helpers
    def _find_stored_image(self, image_hash: str) -> str | None:
        self.settings.ensure_directories()
        for extension in ("jpg", "png"):
            relative = f"uploads/{image_hash}.{extension}"
            if (self.settings.data_dir / relative).exists():
                return relative
        raise ReceiptValidationError(
            "Изображение не найдено. Загрузите чек повторно или сохраните его без фото."
        )

    def check_exact_duplicate(self, image_hash: str | None, exclude_id: int | None = None) -> bool:
        return has_exact_duplicate(self.session, image_hash, exclude_id)
