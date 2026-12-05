"""SQLAlchemy ORM models.

Money columns are integers in kopecks. The column names follow the project
specification (``total_amount``, ``unit_price``, ``limit_amount``) but their
unit is always kopecks; conversion to rubles happens in the API schemas.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Receipt(Base):
    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("total_amount IS NULL OR total_amount >= 0", name="ck_receipt_total_non_negative"),
        Index("ix_receipts_date_store", "purchase_date", "store_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    store_name: Mapped[str | None] = mapped_column(String(200), index=True)
    purchase_date: Mapped[date | None] = mapped_column(Date, index=True)
    purchase_time: Mapped[time | None] = mapped_column(Time)
    # Integer kopecks, never a float.
    total_amount: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="RUB", nullable=False)
    image_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    image_path: Mapped[str | None] = mapped_column(String(500))
    original_filename: Mapped[str | None] = mapped_column(String(255))
    raw_ocr_text: Mapped[str | None] = mapped_column(Text)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    parse_status: Mapped[str] = mapped_column(String(20), default="ok", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list[ReceiptItem]] = relationship(
        back_populates="receipt",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ReceiptItem.position",
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Receipt id={self.id} store={self.store_name!r} total={self.total_amount}>"


class ReceiptItem(Base):
    __tablename__ = "receipt_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_item_quantity_positive"),
        CheckConstraint("unit_price IS NULL OR unit_price >= 0", name="ck_item_unit_price_non_negative"),
        CheckConstraint("total_price IS NULL OR total_price >= 0", name="ck_item_total_non_negative"),
        Index("ix_items_receipt_position", "receipt_id", "position"),
        Index("ix_items_normalized_name", "normalized_name"),
        Index("ix_items_category", "category"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    receipt_id: Mapped[int] = mapped_column(
        ForeignKey("receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_name: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=Decimal("1"), nullable=False)
    # Integer kopecks.
    unit_price: Mapped[int | None] = mapped_column(Integer)
    total_price: Mapped[int | None] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(50), default="Прочее", nullable=False)
    category_confidence: Mapped[float | None] = mapped_column(Float)
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    receipt: Mapped[Receipt] = relationship(back_populates="items")

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<ReceiptItem {self.product_name!r} total={self.total_price}>"


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("year", "month", name="uq_budget_year_month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="ck_budget_month"),
        CheckConstraint("year BETWEEN 2000 AND 2100", name="ck_budget_year"),
        CheckConstraint("limit_amount >= 0", name="ck_budget_limit_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    month: Mapped[int] = mapped_column(Integer, nullable=False)
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    # Integer kopecks.
    limit_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"<Budget {self.month:02d}.{self.year} limit={self.limit_amount}>"
