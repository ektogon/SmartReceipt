from __future__ import annotations

import io
from decimal import Decimal

from PIL import Image


def make_png() -> bytes:
    image = Image.new("RGB", (240, 360), "white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload(client, data: bytes | None = None):
    return client.post(
        "/receipts/upload",
        files={"file": ("receipt.png", data if data is not None else make_png(), "image/png")},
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


def test_health(app) -> None:
    application, client = app
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["ocr_backend"] == "stub"
    assert body["database"] == "ok"
    assert "keywords" in body["categorizer"]


def test_upload_returns_structured_draft(app) -> None:
    application, client = app
    response = upload(client)
    assert response.status_code == 200, response.text
    body = response.json()
    draft = body["draft"]
    assert draft["store_name"] == "ООО ПЯТЁРОЧКА"
    assert draft["purchase_date"] == "2024-03-12"
    assert draft["purchase_time"] == "14:35:00"
    assert Decimal(draft["total_amount"]) == Decimal("638.20")
    assert len(draft["items"]) == 4
    assert {item["category"] for item in draft["items"]} == {
        "Продукты",
        "Бытовая химия",
    }
    assert body["duplicates"] == []
    assert draft["image_hash"]
    assert list(application.state.settings.uploads_dir.glob("*.png"))


def test_full_receipt_flow(app) -> None:
    application, client = app
    upload_response = upload(client)
    assert upload_response.status_code == 200
    draft = upload_response.json()["draft"]
    payload = payload_from_draft(draft)

    created = client.post("/receipts", json=payload)
    assert created.status_code == 201, created.text
    receipt = created.json()
    receipt_id = receipt["id"]
    assert Decimal(receipt["total_amount"]) == Decimal("638.20")
    assert len(receipt["items"]) == 4

    listed = client.get("/receipts")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["item_count"] == 4

    found = client.get(f"/receipts/{receipt_id}")
    assert found.status_code == 200
    assert found.json()["store_name"] == "ООО ПЯТЁРОЧКА"

    updated = client.put(f"/receipts/{receipt_id}", json={"store_name": "Пятёрочка"})
    assert updated.status_code == 200
    assert updated.json()["store_name"] == "Пятёрочка"
    assert len(updated.json()["items"]) == 4

    # Manual category correction is persisted.
    items = updated.json()["items"]
    items[0]["category"] = "Прочее"
    items[0]["category_confidence"] = 1.0
    corrected = client.put(f"/receipts/{receipt_id}", json={"items": items})
    assert corrected.status_code == 200
    assert corrected.json()["items"][0]["category"] == "Прочее"

    summary = client.get("/analytics/summary")
    assert summary.status_code == 200
    assert Decimal(summary.json()["all_time_total"]) == Decimal("638.20")
    assert summary.json()["all_time_count"] == 1

    categories = client.get("/analytics/categories")
    assert categories.status_code == 200
    assert sum(Decimal(row["total"]) for row in categories.json()) == Decimal("638.20")

    monthly = client.get("/analytics/monthly?months=6")
    assert monthly.status_code == 200
    assert len(monthly.json()) == 6

    daily = client.get("/analytics/daily?days=7")
    assert daily.status_code == 200
    assert len(daily.json()) == 7

    budget = client.post(
        "/budget",
        json={"year": 2024, "month": 3, "limit_amount": "1000.00"},
    )
    assert budget.status_code == 200, budget.text
    assert Decimal(budget.json()["limit_amount"]) == Decimal("1000.00")
    assert budget.json()["status"] == "ok"

    fetched_budget = client.get("/budget?year=2024&month=3")
    assert fetched_budget.status_code == 200
    assert Decimal(fetched_budget.json()["spent"]) == Decimal("638.20")

    products = client.get("/prices/products")
    assert products.status_code == 200
    product_rows = products.json()
    assert product_rows
    key = product_rows[0]["normalized_name"]
    history = client.get("/prices/history", params={"normalized_name": key})
    assert history.status_code == 200
    assert history.json()["observations"] == 1

    deleted = client.delete(f"/receipts/{receipt_id}")
    assert deleted.status_code == 204
    assert client.get(f"/receipts/{receipt_id}").status_code == 404


def test_manual_receipt_creation_and_categorisation(app) -> None:
    _, client = app
    response = client.post(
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
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["items"][0]["category"] == "Аптека"
    assert body["image_hash"] is None


def test_exact_duplicate_warning_and_force(app) -> None:
    _, client = app
    first_draft = upload(client).json()["draft"]
    payload = payload_from_draft(first_draft)
    assert client.post("/receipts", json=payload).status_code == 201

    second_upload = upload(client)
    assert second_upload.status_code == 200
    duplicates = second_upload.json()["duplicates"]
    assert len(duplicates) == 1
    assert duplicates[0]["kind"] == "exact"
    assert duplicates[0]["score"] == 1.0

    blocked = client.post("/receipts", json=payload)
    assert blocked.status_code == 409

    forced = client.post("/receipts?force=true", json=payload)
    assert forced.status_code == 201


def test_upload_rejects_corrupted_and_unsupported_files(app) -> None:
    _, client = app
    corrupted = upload(client, b"this is not an image")
    assert corrupted.status_code == 400
    assert "повреждён" in corrupted.json()["detail"]

    empty = upload(client, b"")
    assert empty.status_code == 400

    unsupported = client.post(
        "/receipts/upload",
        files={"file": ("receipt.gif", make_png(), "image/gif")},
    )
    assert unsupported.status_code == 415


def test_validation_errors_are_russian(app) -> None:
    _, client = app
    response = client.get("/receipts?limit=0")
    assert response.status_code == 422
    assert response.json()["detail"] == "Некорректные данные запроса."


def test_reprocess_saved_receipt(app) -> None:
    _, client = app
    draft = upload(client).json()["draft"]
    created = client.post("/receipts", json=payload_from_draft(draft))
    assert created.status_code == 201
    receipt_id = created.json()["id"]

    response = client.post(f"/receipts/{receipt_id}/reprocess")
    assert response.status_code == 200, response.text
    assert len(response.json()["items"]) == 4


def test_filters_by_store_and_product(app) -> None:
    _, client = app
    draft = upload(client).json()["draft"]
    client.post("/receipts", json=payload_from_draft(draft))

    by_store = client.get("/receipts", params={"q": "ПЯТЁРОЧКА"})
    assert by_store.status_code == 200
    assert by_store.json()["total"] == 1

    by_product = client.get("/receipts", params={"q": "молоко"})
    assert by_product.status_code == 200
    assert by_product.json()["total"] == 1

    by_amount = client.get("/receipts", params={"min_amount": "700.00"})
    assert by_amount.json()["total"] == 0

    by_date = client.get("/receipts", params={"date_from": "2024-01-01", "date_to": "2024-12-31"})
    assert by_date.json()["total"] == 1
