"""Expense analytics. All sums are integer kopecks."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import Receipt, ReceiptItem


def _month_start(value: date) -> date:
    return value.replace(day=1)


def _shift_month(value: date, delta: int) -> date:
    month_index = value.year * 12 + (value.month - 1) + delta
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


class AnalyticsService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def summary(self, today: date | None = None) -> dict:
        today = today or date.today()
        week_start = today - timedelta(days=6)
        month_start = _month_start(today)

        def total_and_count(date_from: date | None = None, date_to: date | None = None):
            stmt = select(
                func.count(Receipt.id),
                func.coalesce(func.sum(Receipt.total_amount), 0),
            )
            if date_from is not None:
                stmt = stmt.where(Receipt.purchase_date >= date_from)
            if date_to is not None:
                stmt = stmt.where(Receipt.purchase_date <= date_to)
            count, total = self.session.execute(stmt).one()
            return int(count or 0), int(total or 0)

        all_count, all_total = total_and_count()
        today_count, today_total = total_and_count(today, today)
        week_count, week_total = total_and_count(week_start, today)
        month_count, month_total = total_and_count(month_start, today)

        receipts_with_total = int(
            self.session.execute(
                select(func.count(Receipt.id)).where(Receipt.total_amount.is_not(None))
            ).scalar()
            or 0
        )
        average = round(all_total / receipts_with_total) if receipts_with_total else 0

        min_date, max_date = self.session.execute(
            select(func.min(Receipt.purchase_date), func.max(Receipt.purchase_date))
        ).one()
        without_date = int(
            self.session.execute(
                select(func.count(Receipt.id)).where(Receipt.purchase_date.is_(None))
            ).scalar()
            or 0
        )

        return {
            "all_time_total": all_total,
            "all_time_count": all_count,
            "today_total": today_total,
            "today_count": today_count,
            "week_total": week_total,
            "week_count": week_count,
            "month_total": month_total,
            "month_count": month_count,
            "average_receipt": average,
            "first_purchase_date": min_date,
            "last_purchase_date": max_date,
            "receipts_without_date": without_date,
        }

    def categories(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> list[dict]:
        stmt = (
            select(
                ReceiptItem.category,
                func.coalesce(func.sum(ReceiptItem.total_price), 0).label("total"),
                func.count(ReceiptItem.id).label("items_count"),
            )
            .join(Receipt, ReceiptItem.receipt_id == Receipt.id)
            .where(ReceiptItem.total_price.is_not(None))
            .group_by(ReceiptItem.category)
            .order_by(func.sum(ReceiptItem.total_price).desc())
        )
        if date_from is not None:
            stmt = stmt.where(Receipt.purchase_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Receipt.purchase_date <= date_to)

        rows = self.session.execute(stmt).all()
        return [
            {"category": category or "Прочее", "total": int(total or 0), "items_count": int(count)}
            for category, total, count in rows
        ]

    def monthly(self, months: int = 12, today: date | None = None) -> list[dict]:
        today = today or date.today()
        months = max(1, min(months, 36))
        start = _shift_month(_month_start(today), -(months - 1))

        # Aggregate in Python rather than with SQLite-specific strftime so the
        # same code works with PostgreSQL in deployment.
        stmt = select(Receipt.purchase_date, Receipt.total_amount).where(
            Receipt.purchase_date.is_not(None), Receipt.purchase_date >= start
        )
        grouped: dict[tuple[int, int], list[int]] = {}
        for purchase_date, total_amount in self.session.execute(stmt).all():
            key = (purchase_date.year, purchase_date.month)
            bucket = grouped.setdefault(key, [0, 0])
            bucket[0] += 1
            bucket[1] += int(total_amount or 0)
        rows = {key: (value[0], value[1]) for key, value in grouped.items()}

        result: list[dict] = []
        for offset in range(months):
            point = _shift_month(start, offset)
            count, total = rows.get((point.year, point.month), (0, 0))
            result.append(
                {
                    "year": point.year,
                    "month": point.month,
                    "label": f"{point.month:02d}.{point.year}",
                    "total": total,
                    "count": count,
                }
            )
        return result

    def daily(self, days: int = 30, today: date | None = None) -> list[dict]:
        today = today or date.today()
        days = max(1, min(days, 366))
        start = today - timedelta(days=days - 1)

        stmt = (
            select(
                Receipt.purchase_date,
                func.count(Receipt.id),
                func.coalesce(func.sum(Receipt.total_amount), 0),
            )
            .where(Receipt.purchase_date.is_not(None), Receipt.purchase_date >= start)
            .group_by(Receipt.purchase_date)
        )
        rows = {
            day: (int(count or 0), int(total or 0))
            for day, count, total in self.session.execute(stmt).all()
        }

        result: list[dict] = []
        for offset in range(days):
            point = start + timedelta(days=offset)
            count, total = rows.get(point, (0, 0))
            result.append(
                {
                    "date": point,
                    "label": point.strftime("%d.%m"),
                    "total": total,
                    "count": count,
                }
            )
        return result

    def top_purchases(self, limit: int = 5) -> list[Receipt]:
        limit = max(1, min(limit, 50))
        stmt = (
            select(Receipt)
            .where(Receipt.total_amount.is_not(None))
            .order_by(Receipt.total_amount.desc(), Receipt.id.desc())
            .limit(limit)
        )
        return list(self.session.execute(stmt).scalars().all())

    def month_bounds(self, year: int, month: int) -> tuple[date, date]:
        last_day = calendar.monthrange(year, month)[1]
        return date(year, month, 1), date(year, month, last_day)
