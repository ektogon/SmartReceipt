"""Streamlit smoke tests with a fake HTTP client.

These tests exercise every page without starting FastAPI, PaddleOCR or a
network connection.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP_DIR = ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import common  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402


class FakeAPI:
    base_url = "http://test"

    def health(self) -> dict:
        return {
            "status": "ok",
            "ocr_backend": "paddleocr",
            "categorizer": "keywords",
        }

    def summary(self) -> dict:
        return {
            "all_time_total": "0.00",
            "all_time_count": 0,
            "today_total": "0.00",
            "today_count": 0,
            "week_total": "0.00",
            "week_count": 0,
            "month_total": "0.00",
            "month_count": 0,
            "average_receipt": "0.00",
            "first_purchase_date": None,
            "last_purchase_date": None,
            "receipts_without_date": 0,
        }

    def categories(self, **_kwargs) -> list[dict]:
        return []

    def monthly(self, months: int = 12) -> list[dict]:
        return []

    def daily(self, days: int = 30) -> list[dict]:
        return []

    def top_purchases(self, limit: int = 5) -> list[dict]:
        return []

    def list_receipts(self, **_kwargs) -> dict:
        return {"items": [], "total": 0, "limit": 100, "offset": 0}

    def get_receipt(self, receipt_id: int) -> dict:
        raise AssertionError("no receipt should be requested")

    def get_budget(self, year: int, month: int) -> dict:
        return {
            "year": year,
            "month": month,
            "limit_amount": None,
            "spent": "0.00",
            "remaining": None,
            "percent_used": None,
            "status": "not_set",
            "receipts_count": 0,
        }

    def set_budget(self, year: int, month: int, limit_amount: str) -> dict:
        return self.get_budget(year, month)

    def products(self, query: str | None = None) -> list[dict]:
        return []

    def price_history(self, normalized_name: str, **_kwargs) -> dict:
        return {"points": [], "observations": 0}


PAGES = [
    "app_pages/0_Home.py",
    "app_pages/1_Add_Receipt.py",
    "app_pages/2_Receipt_History.py",
    "app_pages/3_Analytics.py",
    "app_pages/4_Budget.py",
    "app_pages/5_Price_Tracking.py",
]


@pytest.fixture(autouse=True)
def fake_health(monkeypatch):
    monkeypatch.setattr(common, "_cached_health", lambda _base_url: FakeAPI().health())


def test_public_api_url_can_differ_from_internal(monkeypatch) -> None:
    monkeypatch.setenv("SMARTRECEIPT_API_PUBLIC_URL", "http://localhost:8000/")
    assert common.public_api_url(FakeAPI()) == "http://localhost:8000"


@pytest.mark.parametrize("page", PAGES)
def test_streamlit_page_renders_without_ml(page: str) -> None:
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=30)
    at.session_state["api_client"] = FakeAPI()
    at.run()
    if page != "app_pages/0_Home.py":
        at.switch_page(page)
        at.run()
    assert not at.exception, [str(exc.value) for exc in at.exception]
