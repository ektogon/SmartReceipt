"""Expense analytics endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query

from api.deps import get_analytics_service
from api.schemas import (
    AnalyticsSummaryOut,
    CategoryStatOut,
    DailyStatOut,
    MonthlyStatOut,
    TopPurchaseOut,
    category_stat_out,
    money,
)
from services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Аналитика"])


@router.get("/summary", response_model=AnalyticsSummaryOut, summary="Сводка расходов")
def summary(service: AnalyticsService = Depends(get_analytics_service)) -> AnalyticsSummaryOut:
    data = service.summary()
    return AnalyticsSummaryOut(
        all_time_total=money(data["all_time_total"]),
        all_time_count=data["all_time_count"],
        today_total=money(data["today_total"]),
        today_count=data["today_count"],
        week_total=money(data["week_total"]),
        week_count=data["week_count"],
        month_total=money(data["month_total"]),
        month_count=data["month_count"],
        average_receipt=money(data["average_receipt"]),
        first_purchase_date=data["first_purchase_date"],
        last_purchase_date=data["last_purchase_date"],
        receipts_without_date=data["receipts_without_date"],
    )


@router.get("/categories", response_model=list[CategoryStatOut], summary="Расходы по категориям")
def categories(
    date_from: date | None = None,
    date_to: date | None = None,
    service: AnalyticsService = Depends(get_analytics_service),
) -> list[CategoryStatOut]:
    rows = service.categories(date_from=date_from, date_to=date_to)
    grand_total = sum(row["total"] for row in rows)
    return [category_stat_out(row, grand_total) for row in rows]


@router.get("/monthly", response_model=list[MonthlyStatOut], summary="Расходы по месяцам")
def monthly(
    months: int = Query(default=12, ge=1, le=36),
    service: AnalyticsService = Depends(get_analytics_service),
) -> list[MonthlyStatOut]:
    return [
        MonthlyStatOut(
            year=row["year"],
            month=row["month"],
            label=row["label"],
            total=money(row["total"]),
            count=row["count"],
        )
        for row in service.monthly(months=months)
    ]


@router.get("/daily", response_model=list[DailyStatOut], summary="Расходы по дням")
def daily(
    days: int = Query(default=30, ge=1, le=366),
    service: AnalyticsService = Depends(get_analytics_service),
) -> list[DailyStatOut]:
    return [
        DailyStatOut(
            date=row["date"],
            label=row["label"],
            total=money(row["total"]),
            count=row["count"],
        )
        for row in service.daily(days=days)
    ]


@router.get("/top", response_model=list[TopPurchaseOut], summary="Самые дорогие покупки")
def top(
    limit: int = Query(default=5, ge=1, le=50),
    service: AnalyticsService = Depends(get_analytics_service),
) -> list[TopPurchaseOut]:
    return [
        TopPurchaseOut(
            id=receipt.id,
            store_name=receipt.store_name,
            purchase_date=receipt.purchase_date,
            total_amount=money(receipt.total_amount),
        )
        for receipt in service.top_purchases(limit=limit)
    ]
