"""Monthly budget calculation and persistence."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import Receipt
from database.repository import BudgetRepository
from services.analytics_service import AnalyticsService
from utils.money import to_kopecks


class BudgetService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.repository = BudgetRepository(session)
        self.analytics = AnalyticsService(session)

    def get(self, year: int, month: int) -> dict:
        if not 1 <= month <= 12:
            raise ValueError("Месяц должен быть от 1 до 12.")
        if not 2000 <= year <= 2100:
            raise ValueError("Год должен быть в диапазоне 2000–2100.")

        budget = self.repository.get(year, month)
        start, end = self.analytics.month_bounds(year, month)
        spent = int(
            self.session.execute(
                select(func.coalesce(func.sum(Receipt.total_amount), 0)).where(
                    Receipt.purchase_date >= start,
                    Receipt.purchase_date <= end,
                    Receipt.total_amount.is_not(None),
                )
            ).scalar()
            or 0
        )
        count = int(
            self.session.execute(
                select(func.count(Receipt.id)).where(
                    Receipt.purchase_date >= start,
                    Receipt.purchase_date <= end,
                )
            ).scalar()
            or 0
        )

        if budget is None:
            return {
                "year": year,
                "month": month,
                "limit_amount": None,
                "spent": spent,
                "remaining": None,
                "percent_used": None,
                "status": "not_set",
                "receipts_count": count,
            }

        limit = int(budget.limit_amount)
        remaining = limit - spent
        if limit > 0:
            percent = (Decimal(spent) / Decimal(limit) * 100).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
        else:
            percent = Decimal("100.0") if spent > 0 else Decimal("0.0")

        if spent > limit:
            status = "exceeded"
        elif limit > 0 and percent >= 80:
            status = "warning"
        else:
            status = "ok"

        return {
            "year": year,
            "month": month,
            "limit_amount": limit,
            "spent": spent,
            "remaining": remaining,
            "percent_used": percent,
            "status": status,
            "receipts_count": count,
        }

    def set_limit(self, year: int, month: int, limit_amount) -> dict:
        if not 1 <= month <= 12:
            raise ValueError("Месяц должен быть от 1 до 12.")
        if not 2000 <= year <= 2100:
            raise ValueError("Год должен быть в диапазоне 2000–2100.")
        limit = to_kopecks(limit_amount)
        self.repository.upsert(year, month, limit)
        return self.get(year, month)
