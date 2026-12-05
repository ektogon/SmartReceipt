from __future__ import annotations

from datetime import date
from decimal import Decimal

from services.price_service import PriceService
from utils.text import normalize_product_name


def _seed(session, add_receipt) -> None:
    add_receipt(
        store="Магнит",
        purchase_date=date(2024, 1, 10),
        total=8990,
        items=[("Молоко 3,2% 1Л", Decimal("1"), 8990, 8990)],
    )
    add_receipt(
        store="Пятерочка",
        purchase_date=date(2024, 2, 10),
        total=9990,
        items=[("Молоко 3,2% 1Л", Decimal("1"), 9990, 9990)],
    )
    add_receipt(
        store="Магнит",
        purchase_date=date(2024, 3, 10),
        total=9590,
        items=[("Молоко 3,2% 1Л", Decimal("1"), 9590, 9590)],
    )
    add_receipt(
        store="Лента",
        purchase_date=date(2024, 3, 12),
        total=24900,
        items=[("Сыр Российский", Decimal("1"), 24900, 24900)],
    )


def test_price_history_statistics(session, add_receipt) -> None:
    _seed(session, add_receipt)
    service = PriceService(session)
    key = normalize_product_name("Молоко 3,2% 1Л")

    data = service.history(key)
    assert data["observations"] == 3
    assert data["min_price"] == 8990
    assert data["max_price"] == 9990
    assert data["average_price"] == 9523
    assert data["first_price"] == 8990
    assert data["last_price"] == 9590
    assert data["change_percent"] == Decimal("6.7")
    assert [point["store_name"] for point in data["points"]] == [
        "Магнит",
        "Пятерочка",
        "Магнит",
    ]


def test_price_comparison_between_stores(session, add_receipt) -> None:
    _seed(session, add_receipt)
    data = PriceService(session).history(normalize_product_name("Молоко 3,2% 1Л"))
    by_store = {row["store_name"]: row for row in data["by_store"]}
    assert by_store["Магнит"]["average_price"] == 9290
    assert by_store["Пятерочка"]["average_price"] == 9990


def test_product_list(session, add_receipt) -> None:
    _seed(session, add_receipt)
    rows = PriceService(session).list_products()
    names = {row["display_name"] for row in rows}
    assert "Молоко 3,2% 1Л" in names
    assert "Сыр Российский" in names


def test_similar_names_are_suggestions_not_merged(session, add_receipt) -> None:
    _seed(session, add_receipt)
    service = PriceService(session)
    key = normalize_product_name("Сыр Российский")

    data = service.history(key)
    assert data["observations"] == 1
    similar = service.similar_names("сыр российский 200", threshold=0.8)
    assert any(row["normalized_name"] == key for row in similar)


def test_unknown_product_returns_empty_history(session) -> None:
    data = PriceService(session).history("несуществующий товар")
    assert data["observations"] == 0
    assert data["points"] == []
