from __future__ import annotations

from datetime import date
from decimal import Decimal

from ml.duplicate_detector import find_duplicates, has_exact_duplicate


def test_exact_duplicate_by_image_hash(session, add_receipt) -> None:
    image_hash = "a" * 64
    add_receipt(
        image_hash=image_hash,
        items=[("Молоко", Decimal("1"), 8990, 8990)],
    )

    candidates = find_duplicates(
        session,
        image_hash=image_hash,
        store_name="Магнит",
        purchase_date=date(2024, 3, 15),
        total_amount=10000,
        item_names=["Молоко"],
    )
    assert len(candidates) == 1
    assert candidates[0].kind == "exact"
    assert candidates[0].score == 1.0


def test_probable_duplicate_by_store_date_total_and_items(session, add_receipt) -> None:
    add_receipt(
        image_hash="b" * 64,
        store="Магнит",
        purchase_date=date(2024, 3, 15),
        total=10000,
        items=[("Молоко", Decimal("1"), 5000, 5000), ("Хлеб", Decimal("1"), 5000, 5000)],
    )

    candidates = find_duplicates(
        session,
        image_hash="c" * 64,
        store_name="Магнит",
        purchase_date=date(2024, 3, 15),
        total_amount=10000,
        item_names=["Молоко", "Хлеб"],
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.kind == "probable"
    assert candidate.score >= 0.7
    assert "Совпадает магазин" in candidate.reasons
    assert "Совпадает дата" in candidate.reasons


def test_no_false_positive_for_different_receipt(session, add_receipt) -> None:
    add_receipt(
        image_hash="d" * 64,
        store="Лента",
        purchase_date=date(2024, 1, 1),
        total=5000,
        items=[("Сыр", Decimal("1"), 5000, 5000)],
    )

    candidates = find_duplicates(
        session,
        image_hash="e" * 64,
        store_name="Магнит",
        purchase_date=date(2024, 3, 15),
        total_amount=10000,
        item_names=["Молоко"],
    )
    assert candidates == []


def test_exclude_current_receipt(session, add_receipt) -> None:
    image_hash = "f" * 64
    receipt = add_receipt(image_hash=image_hash)
    assert has_exact_duplicate(session, image_hash)
    assert not has_exact_duplicate(session, image_hash, exclude_id=receipt.id)
    assert (
        find_duplicates(
            session,
            image_hash=image_hash,
            store_name="Магнит",
            purchase_date=date(2024, 3, 15),
            total_amount=10000,
            exclude_id=receipt.id,
        )
        == []
    )
