"""Additional API coverage that does not require the ML stack."""

from __future__ import annotations

import io
from decimal import Decimal

from PIL import Image


def make_png(size: tuple[int, int] = (240, 360)) -> bytes:
    image = Image.new("RGB", size, "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client, data: bytes | None = None):
    return client.post(
        "/receipts/upload",
        files={
            "file": (
                "receipt.png",
                data if data is not None else make_png(),
                "image/png",
            )
        },
    )


def payload_from_draft(draft: dict) -> dict:
    return {
        "store_name": draft["store_name"],
        "purchase_date": draft["purchase_date"],
        "purchase_time": draft["purchase_time"],
        "total_amount": draft["total_amount"],
        "image_hash": draft["image_hash"],
        "original_filename": draft["original_filename"],
        "raw_ocr_text": draft["raw_text"],
        "ocr_confidence": draft["ocr_confidence"],
        "parse_status": draft["status"],
        "items": [
            {
                "product_name": item["product_name"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "total_price": item["total_price"],
                "category": item["category"],
                "category_confidence": item["category_confidence"],
            }
            for item in draft["items"]
        ],
    }


def save_uploaded_receipt(client) -> dict:
    draft = upload(client).json()["draft"]
    response = client.post("/receipts", json=payload_from_draft(draft))
    assert response.status_code == 201, response.text
    return response.json()


def test_root_reports_service_links(app) -> None:
    _, client = app
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["health"] == "/health"
    assert response.json()["docs"] == "/docs"


def test_analytics_top_and_category_date_filters(app) -> None:
    _, client = app
    save_uploaded_receipt(client)

    top = client.get("/analytics/top", params={"limit": 1})
    assert top.status_code == 200
    assert len(top.json()) == 1
    assert Decimal(top.json()[0]["total_amount"]) == Decimal("638.20")

    inside = client.get(
        "/analytics/categories",
        params={"date_from": "2024-03-01", "date_to": "2024-03-31"},
    )
    assert inside.status_code == 200
    assert inside.json()

    outside = client.get(
        "/analytics/categories",
        params={"date_from": "2025-01-01", "date_to": "2025-01-31"},
    )
    assert outside.status_code == 200
    assert outside.json() == []


def test_budget_not_set_warning_and_exceeded(app) -> None:
    _, client = app
    save_uploaded_receipt(client)

    not_set = client.get("/budget", params={"year": 2024, "month": 3})
    assert not_set.status_code == 200
    assert not_set.json()["status"] == "not_set"
    assert Decimal(not_set.json()["spent"]) == Decimal("638.20")

    warning = client.post(
        "/budget",
        json={"year": 2024, "month": 3, "limit_amount": "700.00"},
    )
    assert warning.status_code == 200
    assert warning.json()["status"] == "warning"

    exceeded = client.post(
        "/budget",
        json={"year": 2024, "month": 3, "limit_amount": "600.00"},
    )
    assert exceeded.status_code == 200
    assert exceeded.json()["status"] == "exceeded"
    assert Decimal(exceeded.json()["remaining"]) == Decimal("-38.20")


def test_budget_and_price_validation(app) -> None:
    _, client = app

    missing_key = client.get("/prices/history")
    assert missing_key.status_code == 422
    assert "normalized_name" in missing_key.json()["detail"]

    unknown = client.get(
        "/prices/history",
        params={"normalized_name": "несуществующий-товар"},
    )
    assert unknown.status_code == 404

    invalid_budget = client.post(
        "/budget",
        json={"year": 2024, "month": 13, "limit_amount": "100.00"},
    )
    assert invalid_budget.status_code == 422


def test_receipt_not_found_paths(app) -> None:
    _, client = app
    assert client.get("/receipts/999").status_code == 404
    assert client.put("/receipts/999", json={"store_name": "X"}).status_code == 404
    assert client.delete("/receipts/999").status_code == 404
    assert client.post("/receipts/999/reprocess").status_code == 404


def test_list_validation_and_pagination(app) -> None:
    _, client = app
    save_uploaded_receipt(client)

    bad_dates = client.get(
        "/receipts",
        params={"date_from": "2024-12-31", "date_to": "2024-01-01"},
    )
    assert bad_dates.status_code == 422
    assert "Дата начала" in bad_dates.json()["detail"]

    bad_amounts = client.get(
        "/receipts",
        params={"min_amount": "1000.00", "max_amount": "100.00"},
    )
    assert bad_amounts.status_code == 422
    assert "Минимальная сумма" in bad_amounts.json()["detail"]

    page = client.get("/receipts", params={"limit": 1, "offset": 0})
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["limit"] == 1
    assert page.json()["offset"] == 0


def test_upload_too_large_is_rejected(app) -> None:
    _, client = app
    too_large = b"x" * (5 * 1024 * 1024 + 1)
    response = upload(client, too_large)
    assert response.status_code == 413
    assert "слишком большой" in response.json()["detail"].lower()


def test_reprocess_without_stored_image_is_rejected(app) -> None:
    _, client = app
    created = client.post(
        "/receipts",
        json={
            "store_name": "Аптека",
            "purchase_date": "2024-04-01",
            "total_amount": "350.00",
            "items": [
                {
                    "product_name": "Витамин D3",
                    "quantity": 1,
                    "unit_price": "350.00",
                    "total_price": "350.00",
                }
            ],
        },
    )
    assert created.status_code == 201
    response = client.post(f"/receipts/{created.json()['id']}/reprocess")
    assert response.status_code == 400
    assert "изображен" in response.json()["detail"].lower()


def test_manual_receipt_requires_total_or_items(app) -> None:
    _, client = app
    response = client.post("/receipts", json={"store_name": "Пустой"})
    assert response.status_code == 400
    assert "итог" in response.json()["detail"].lower()
