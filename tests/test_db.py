"""Database, migration and repository tests without the ML stack."""

from __future__ import annotations

from sqlalchemy import func, select, text

from database.migrations import SCHEMA_VERSION, run_migrations
from database.models import ReceiptItem
from database.repository import ReceiptFilters, ReceiptRepository


def test_migrations_are_idempotent(db) -> None:
    assert run_migrations(db.engine) == SCHEMA_VERSION
    assert run_migrations(db.engine) == SCHEMA_VERSION
    with db.engine.connect() as connection:
        version = int(connection.execute(text("PRAGMA user_version")).scalar() or 0)
    assert version == SCHEMA_VERSION


def test_receipt_delete_cascades_items(session, add_receipt) -> None:
    receipt = add_receipt(
        items=[
            ("Молоко", "1", 8000, 8000),
            ("Хлеб", "1", 5000, 5000),
        ]
    )
    receipt_id = receipt.id
    assert session.execute(select(func.count(ReceiptItem.id))).scalar() == 2

    repository = ReceiptRepository(session)
    repository.delete(receipt)
    session.flush()

    assert session.execute(select(func.count(ReceiptItem.id))).scalar() == 0
    assert repository.get(receipt_id) is None


def test_repository_filters_by_query_and_amount(session, add_receipt) -> None:
    add_receipt(
        store="Пятёрочка",
        total=63820,
        items=[("Молоко", "1", 17980, 17980)],
    )
    add_receipt(
        store="Магнит",
        total=10000,
        items=[("Хлеб", "1", 10000, 10000)],
    )
    repository = ReceiptRepository(session)

    by_store, total = repository.list(ReceiptFilters(query="Пятёрочка"))
    assert total == 1
    assert by_store[0].store_name == "Пятёрочка"

    by_product, total = repository.list(ReceiptFilters(query="молоко"))
    assert total == 1
    assert by_product[0].store_name == "Пятёрочка"

    by_amount, total = repository.list(
        ReceiptFilters(min_amount=20000, max_amount=70000)
    )
    assert total == 1
    assert by_amount[0].store_name == "Пятёрочка"
