from __future__ import annotations

from datetime import date
from decimal import Decimal

from services.analytics_service import AnalyticsService


def _seed(session, add_receipt) -> None:
    add_receipt(
        purchase_date=date(2024, 3, 15),
        total=10000,
        items=[
            ("Молоко", Decimal("1"), 6000, 6000),
            ("Порошок", Decimal("1"), 4000, 4000),
        ],
    )
    add_receipt(
        purchase_date=date(2024, 3, 10),
        total=5000,
        items=[("Хлеб", Decimal("1"), 5000, 5000)],
    )
    add_receipt(
        purchase_date=date(2024, 3, 2),
        total=3000,
        items=[("Футболка", Decimal("1"), 3000, 3000)],
    )
    add_receipt(
        purchase_date=date(2024, 2, 20),
        total=20000,
        items=[("Мясо", Decimal("1"), 20000, 20000)],
    )
    add_receipt(
        purchase_date=date(2024, 1, 15),
        total=7000,
        items=[("Бензин", Decimal("1"), 7000, 7000)],
    )
    add_receipt(
        purchase_date=None,
        total=4000,
        items=[("Витамины", Decimal("1"), 4000, 4000)],
    )


def test_summary_periods(session, add_receipt) -> None:
    _seed(session, add_receipt)
    summary = AnalyticsService(session).summary(today=date(2024, 3, 15))

    assert summary["all_time_total"] == 49000
    assert summary["all_time_count"] == 6
    assert summary["today_total"] == 10000
    assert summary["week_total"] == 15000
    assert summary["month_total"] == 18000
    assert summary["average_receipt"] == 8167
    assert summary["first_purchase_date"] == date(2024, 1, 15)
    assert summary["last_purchase_date"] == date(2024, 3, 15)
    assert summary["receipts_without_date"] == 1


def test_category_distribution(session, add_receipt) -> None:
    _seed(session, add_receipt)
    # Categories are stored on items; the helper defaults them to "Прочее".
    from database.models import ReceiptItem

    session.query(ReceiptItem).filter(ReceiptItem.product_name == "Молоко").update(
        {"category": "Продукты"}
    )
    session.query(ReceiptItem).filter(ReceiptItem.product_name == "Хлеб").update(
        {"category": "Продукты"}
    )
    session.query(ReceiptItem).filter(ReceiptItem.product_name == "Мясо").update(
        {"category": "Продукты"}
    )
    session.query(ReceiptItem).filter(ReceiptItem.product_name == "Порошок").update(
        {"category": "Бытовая химия"}
    )
    session.flush()

    rows = AnalyticsService(session).categories()
    by_category = {row["category"]: row["total"] for row in rows}
    assert by_category["Продукты"] == 31000
    assert by_category["Бытовая химия"] == 4000
    assert by_category["Прочее"] == 14000


def test_monthly_series_is_zero_filled(session, add_receipt) -> None:
    _seed(session, add_receipt)
    rows = AnalyticsService(session).monthly(months=3, today=date(2024, 3, 15))

    assert [row["label"] for row in rows] == ["01.2024", "02.2024", "03.2024"]
    assert [row["total"] for row in rows] == [7000, 20000, 18000]
    assert [row["count"] for row in rows] == [1, 1, 3]


def test_daily_series(session, add_receipt) -> None:
    _seed(session, add_receipt)
    rows = AnalyticsService(session).daily(days=5, today=date(2024, 3, 15))

    assert len(rows) == 5
    assert rows[-1]["date"] == date(2024, 3, 15)
    assert rows[-1]["total"] == 10000
    assert rows[0]["total"] == 0


def test_top_purchases(session, add_receipt) -> None:
    _seed(session, add_receipt)
    top = AnalyticsService(session).top_purchases(limit=3)
    assert [receipt.total_amount for receipt in top] == [20000, 10000, 7000]
