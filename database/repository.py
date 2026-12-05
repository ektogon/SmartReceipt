"""Repository layer: all SQL lives here, services stay storage-agnostic."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from database.models import Budget, Receipt, ReceiptItem


@dataclass(slots=True)
class ReceiptFilters:
    query: str | None = None
    date_from: date | None = None
    date_to: date | None = None
    min_amount: int | None = None  # kopecks
    max_amount: int | None = None  # kopecks
    limit: int = 50
    offset: int = 0


def _apply_filters(stmt: Select, filters: ReceiptFilters) -> Select:
    if filters.query:
        pattern = f"%{filters.query.strip()}%"
        item_exists = (
            select(ReceiptItem.id)
            .where(
                ReceiptItem.receipt_id == Receipt.id,
                or_(
                    ReceiptItem.product_name.ilike(pattern),
                    ReceiptItem.normalized_name.ilike(pattern),
                ),
            )
            .exists()
        )
        stmt = stmt.where(or_(Receipt.store_name.ilike(pattern), item_exists))
    if filters.date_from:
        stmt = stmt.where(Receipt.purchase_date >= filters.date_from)
    if filters.date_to:
        stmt = stmt.where(Receipt.purchase_date <= filters.date_to)
    if filters.min_amount is not None:
        stmt = stmt.where(Receipt.total_amount >= filters.min_amount)
    if filters.max_amount is not None:
        stmt = stmt.where(Receipt.total_amount <= filters.max_amount)
    return stmt


class ReceiptRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, receipt_id: int) -> Receipt | None:
        stmt = (
            select(Receipt)
            .options(selectinload(Receipt.items))
            .where(Receipt.id == receipt_id)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def list(self, filters: ReceiptFilters) -> tuple[list[Receipt], int]:
        count_stmt = _apply_filters(select(func.count(Receipt.id)), filters)
        total = int(self.session.execute(count_stmt).scalar() or 0)

        stmt = _apply_filters(select(Receipt), filters)
        stmt = (
            stmt.options(selectinload(Receipt.items))
            .order_by(Receipt.purchase_date.desc(), Receipt.id.desc())
            .limit(filters.limit)
            .offset(filters.offset)
        )
        receipts = list(self.session.execute(stmt).scalars().all())
        return receipts, total

    def recent(self, limit: int = 5) -> list[Receipt]:
        stmt = (
            select(Receipt)
            .options(selectinload(Receipt.items))
            .order_by(Receipt.created_at.desc(), Receipt.id.desc())
            .limit(limit)
        )
        return list(self.session.execute(stmt).scalars().all())

    def add(self, receipt: Receipt, items: list[ReceiptItem]) -> Receipt:
        for position, item in enumerate(items):
            item.position = position
        receipt.items = items
        self.session.add(receipt)
        self.session.flush()
        return receipt

    def update(
        self,
        receipt: Receipt,
        fields: dict,
        items: list[ReceiptItem] | None,
    ) -> Receipt:
        for key, value in fields.items():
            setattr(receipt, key, value)
        if items is not None:
            receipt.items.clear()
            for position, item in enumerate(items):
                item.position = position
                receipt.items.append(item)
        self.session.flush()
        return receipt

    def delete(self, receipt: Receipt) -> None:
        self.session.delete(receipt)
        self.session.flush()

    def find_by_hash(self, image_hash: str) -> list[Receipt]:
        stmt = (
            select(Receipt)
            .options(selectinload(Receipt.items))
            .where(Receipt.image_hash == image_hash)
            .order_by(Receipt.id.asc())
        )
        return list(self.session.execute(stmt).scalars().all())

    def find_duplicate_candidates(
        self,
        *,
        store_name: str | None,
        purchase_date: date | None,
        total_amount: int | None,
        exclude_id: int | None = None,
        limit: int = 20,
    ) -> list[Receipt]:
        conditions = []
        if total_amount is not None:
            conditions.append(Receipt.total_amount == total_amount)
        if store_name:
            conditions.append(Receipt.store_name.ilike(f"%{store_name.strip()}%"))
        if purchase_date:
            conditions.append(Receipt.purchase_date == purchase_date)
        if not conditions:
            return []

        stmt = (
            select(Receipt)
            .options(selectinload(Receipt.items))
            .where(or_(*conditions))
        )
        if exclude_id is not None:
            stmt = stmt.where(Receipt.id != exclude_id)
        stmt = stmt.order_by(Receipt.purchase_date.desc(), Receipt.id.desc()).limit(limit)
        return list(self.session.execute(stmt).scalars().all())


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, year: int, month: int) -> Budget | None:
        stmt = select(Budget).where(Budget.year == year, Budget.month == month)
        return self.session.execute(stmt).scalar_one_or_none()

    def upsert(self, year: int, month: int, limit_amount: int) -> Budget:
        budget = self.get(year, month)
        if budget is None:
            budget = Budget(year=year, month=month, limit_amount=limit_amount)
            self.session.add(budget)
        else:
            budget.limit_amount = limit_amount
        self.session.flush()
        return budget
