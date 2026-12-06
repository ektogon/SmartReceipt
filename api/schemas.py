"""Pydantic schemas.

Internally money is stored as integer kopecks. The public API exposes rubles
as ``Decimal`` (serialised by Pydantic as a JSON string) so no precision is
lost in transport.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from database.models import Receipt, ReceiptItem
from ml.receipt_parser import ParsedReceipt
from services.receipt_service import DraftItem, UploadResult
from utils.categories import CATEGORIES
from utils.money import kopecks_to_decimal


class ItemIn(BaseModel):
    product_name: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(default=Decimal("1"), gt=0)
    unit_price: Decimal | None = Field(default=None, ge=0)
    total_price: Decimal | None = Field(default=None, ge=0)
    category: str | None = None
    category_confidence: float | None = Field(default=None, ge=0, le=1)


class ReceiptCreate(BaseModel):
    store_name: str | None = Field(default=None, max_length=200)
    purchase_date: date | None = None
    purchase_time: time | None = None
    total_amount: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="RUB", min_length=3, max_length=3)
    image_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    original_filename: str | None = Field(default=None, max_length=255)
    raw_ocr_text: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    parse_status: Literal["ok", "partial", "failed"] = "ok"
    items: list[ItemIn] = Field(default_factory=list)


class ReceiptUpdate(BaseModel):
    store_name: str | None = Field(default=None, max_length=200)
    purchase_date: date | None = None
    purchase_time: time | None = None
    total_amount: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    raw_ocr_text: str | None = None
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    parse_status: Literal["ok", "partial", "failed"] | None = None
    items: list[ItemIn] | None = None


class ItemOut(BaseModel):
    id: int
    product_name: str
    normalized_name: str
    quantity: Decimal
    unit_price: Decimal | None
    total_price: Decimal | None
    category: str
    category_confidence: float | None
    position: int


class ReceiptOut(BaseModel):
    id: int
    store_name: str | None
    purchase_date: date | None
    purchase_time: time | None
    total_amount: Decimal | None
    currency: str
    image_hash: str | None
    original_filename: str | None
    raw_ocr_text: str | None
    ocr_confidence: float | None
    parse_status: str
    created_at: datetime
    updated_at: datetime
    items: list[ItemOut]


class ReceiptSummaryOut(BaseModel):
    id: int
    store_name: str | None
    purchase_date: date | None
    purchase_time: time | None
    total_amount: Decimal | None
    currency: str
    item_count: int
    parse_status: str
    created_at: datetime


class ReceiptListOut(BaseModel):
    items: list[ReceiptSummaryOut]
    total: int
    limit: int
    offset: int


class DraftItemOut(BaseModel):
    product_name: str
    quantity: Decimal
    unit_price: Decimal | None
    total_price: Decimal | None
    category: str
    category_confidence: float | None


class DuplicateOut(BaseModel):
    receipt_id: int
    kind: Literal["exact", "probable"]
    score: float
    store_name: str | None
    purchase_date: date | None
    total_amount: Decimal | None
    reasons: list[str]


class DraftOut(BaseModel):
    store_name: str | None
    purchase_date: date | None
    purchase_time: time | None
    total_amount: Decimal | None
    items: list[DraftItemOut]
    status: str
    warnings: list[str]
    raw_text: str
    ocr_confidence: float | None
    ocr_engine: str
    ocr_duration_ms: int
    image_hash: str
    original_filename: str


class UploadResponse(BaseModel):
    draft: DraftOut
    duplicates: list[DuplicateOut]


class AnalyticsSummaryOut(BaseModel):
    all_time_total: Decimal
    all_time_count: int
    today_total: Decimal
    today_count: int
    week_total: Decimal
    week_count: int
    month_total: Decimal
    month_count: int
    average_receipt: Decimal
    first_purchase_date: date | None
    last_purchase_date: date | None
    receipts_without_date: int


class CategoryStatOut(BaseModel):
    category: str
    total: Decimal
    items_count: int
    percent: Decimal


class MonthlyStatOut(BaseModel):
    year: int
    month: int
    label: str
    total: Decimal
    count: int


class DailyStatOut(BaseModel):
    date: date
    label: str
    total: Decimal
    count: int


class TopPurchaseOut(BaseModel):
    id: int
    store_name: str | None
    purchase_date: date | None
    total_amount: Decimal


class BudgetOut(BaseModel):
    year: int
    month: int
    limit_amount: Decimal | None
    spent: Decimal
    remaining: Decimal | None
    percent_used: Decimal | None
    status: Literal["not_set", "ok", "warning", "exceeded"]
    receipts_count: int


class BudgetSetIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    limit_amount: Decimal = Field(ge=0)


class ProductOut(BaseModel):
    normalized_name: str
    display_name: str | None
    observations: int
    min_price: Decimal | None
    max_price: Decimal | None
    last_date: date | None


class PricePointOut(BaseModel):
    date: date
    store_name: str | None
    product_name: str
    quantity: Decimal
    unit_price: Decimal
    total_price: Decimal | None
    receipt_id: int


class StorePriceOut(BaseModel):
    store_name: str
    observations: int
    min_price: Decimal
    max_price: Decimal
    average_price: Decimal


class SimilarNameOut(BaseModel):
    normalized_name: str
    similarity: float


class PriceHistoryOut(BaseModel):
    normalized_name: str
    display_name: str | None
    observations: int
    min_price: Decimal | None
    max_price: Decimal | None
    average_price: Decimal | None
    first_price: Decimal | None
    last_price: Decimal | None
    change_percent: Decimal | None
    first_date: date | None
    last_date: date | None
    points: list[PricePointOut]
    by_store: list[StorePriceOut]
    similar_names: list[SimilarNameOut]


class HealthOut(BaseModel):
    status: str
    app: str
    version: str
    ocr_backend: str
    categorizer: str
    database: str


# ---------------------------------------------------------------------------
# ORM -> schema helpers
# ---------------------------------------------------------------------------
def money(value: int | None) -> Decimal | None:
    return kopecks_to_decimal(value)


def item_out(item: ReceiptItem) -> ItemOut:
    return ItemOut(
        id=item.id,
        product_name=item.product_name,
        normalized_name=item.normalized_name,
        quantity=item.quantity,
        unit_price=money(item.unit_price),
        total_price=money(item.total_price),
        category=item.category,
        category_confidence=item.category_confidence,
        position=item.position,
    )


def receipt_out(receipt: Receipt) -> ReceiptOut:
    return ReceiptOut(
        id=receipt.id,
        store_name=receipt.store_name,
        purchase_date=receipt.purchase_date,
        purchase_time=receipt.purchase_time,
        total_amount=money(receipt.total_amount),
        currency=receipt.currency,
        image_hash=receipt.image_hash,
        original_filename=receipt.original_filename,
        raw_ocr_text=receipt.raw_ocr_text,
        ocr_confidence=receipt.ocr_confidence,
        parse_status=receipt.parse_status,
        created_at=receipt.created_at,
        updated_at=receipt.updated_at,
        items=[item_out(item) for item in receipt.items],
    )


def receipt_summary_out(receipt: Receipt) -> ReceiptSummaryOut:
    return ReceiptSummaryOut(
        id=receipt.id,
        store_name=receipt.store_name,
        purchase_date=receipt.purchase_date,
        purchase_time=receipt.purchase_time,
        total_amount=money(receipt.total_amount),
        currency=receipt.currency,
        item_count=len(receipt.items),
        parse_status=receipt.parse_status,
        created_at=receipt.created_at,
    )


def draft_item_out(item: DraftItem) -> DraftItemOut:
    return DraftItemOut(
        product_name=item.product_name,
        quantity=item.quantity,
        unit_price=money(item.unit_price),
        total_price=money(item.total_price),
        category=item.category,
        category_confidence=item.category_confidence,
    )


def draft_out(parsed: ParsedReceipt, upload: UploadResult) -> DraftOut:
    return DraftOut(
        store_name=parsed.store_name,
        purchase_date=parsed.purchase_date,
        purchase_time=parsed.purchase_time,
        total_amount=money(parsed.total_amount),
        items=[draft_item_out(item) for item in upload.items],
        status=parsed.status,
        warnings=parsed.warnings,
        raw_text=parsed.raw_text,
        ocr_confidence=upload.ocr.confidence,
        ocr_engine=upload.ocr.engine,
        ocr_duration_ms=upload.ocr.duration_ms,
        image_hash=upload.image_hash,
        original_filename=upload.original_filename,
    )


def duplicate_out(candidate) -> DuplicateOut:
    receipt = candidate.receipt
    return DuplicateOut(
        receipt_id=receipt.id,
        kind=candidate.kind,
        score=candidate.score,
        store_name=receipt.store_name,
        purchase_date=receipt.purchase_date,
        total_amount=money(receipt.total_amount),
        reasons=candidate.reasons,
    )


def category_stat_out(row: dict, grand_total: int) -> CategoryStatOut:
    total = row["total"]
    percent = Decimal("0")
    if grand_total:
        percent = (Decimal(total) / Decimal(grand_total) * 100).quantize(Decimal("0.1"))
    return CategoryStatOut(
        category=row["category"],
        total=money(total),
        items_count=row["items_count"],
        percent=percent,
    )


def budget_out(data: dict) -> BudgetOut:
    return BudgetOut(
        year=data["year"],
        month=data["month"],
        limit_amount=money(data["limit_amount"]),
        spent=money(data["spent"]),
        remaining=money(data["remaining"]),
        percent_used=data["percent_used"],
        status=data["status"],
        receipts_count=data["receipts_count"],
    )


def product_out(row: dict) -> ProductOut:
    return ProductOut(
        normalized_name=row["normalized_name"],
        display_name=row["display_name"],
        observations=row["observations"],
        min_price=money(row["min_price"]),
        max_price=money(row["max_price"]),
        last_date=row["last_date"],
    )


def price_history_out(data: dict) -> PriceHistoryOut:
    return PriceHistoryOut(
        normalized_name=data["normalized_name"],
        display_name=data["display_name"],
        observations=data["observations"],
        min_price=money(data["min_price"]),
        max_price=money(data["max_price"]),
        average_price=money(data["average_price"]),
        first_price=money(data["first_price"]),
        last_price=money(data["last_price"]),
        change_percent=data["change_percent"],
        first_date=data["first_date"],
        last_date=data["last_date"],
        points=[
            PricePointOut(
                date=point["date"],
                store_name=point["store_name"],
                product_name=point["product_name"],
                quantity=point["quantity"],
                unit_price=money(point["unit_price"]),
                total_price=money(point["total_price"]),
                receipt_id=point["receipt_id"],
            )
            for point in data["points"]
        ],
        by_store=[
            StorePriceOut(
                store_name=row["store_name"],
                observations=row["observations"],
                min_price=money(row["min_price"]),
                max_price=money(row["max_price"]),
                average_price=money(row["average_price"]),
            )
            for row in data["by_store"]
        ],
        similar_names=[
            SimilarNameOut(
                normalized_name=row["normalized_name"], similarity=row["similarity"]
            )
            for row in data["similar_names"]
        ],
    )


__all__ = ["CATEGORIES", "ConfigDict"]
