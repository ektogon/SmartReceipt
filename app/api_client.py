"""HTTP client used by the Streamlit frontend to talk to FastAPI."""

from __future__ import annotations

import os
from typing import Any

import requests


class APIError(Exception):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _default_base_url() -> str:
    try:
        import streamlit as st

        if "SMARTRECEIPT_API_URL" in st.secrets:
            return str(st.secrets["SMARTRECEIPT_API_URL"]).rstrip("/")
    except Exception:  # noqa: BLE001 - secrets are optional outside Streamlit
        pass
    return os.getenv("SMARTRECEIPT_API_URL", "http://localhost:8000").rstrip("/")


class SmartReceiptAPI:
    def __init__(self, base_url: str | None = None, timeout: int = 20) -> None:
        self.base_url = (base_url or _default_base_url()).rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _request(
        self,
        method: str,
        path: str,
        *,
        timeout: int | tuple[int, int] | None = None,
        **kwargs: Any,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(
                method,
                url,
                timeout=timeout or self.timeout,
                **kwargs,
            )
        except requests.Timeout as exc:
            raise APIError(
                "API не ответил вовремя. Попробуйте ещё раз; распознавание больших "
                "фотографий может занимать до минуты."
            ) from exc
        except requests.ConnectionError as exc:
            raise APIError(
                "Не удалось подключиться к API. Проверьте, что FastAPI запущен, "
                f"и адрес SMARTRECEIPT_API_URL (сейчас {self.base_url})."
            ) from exc
        except requests.RequestException as exc:
            raise APIError(f"Ошибка сети при обращении к API: {exc}") from exc

        if response.status_code >= 400:
            message = self._extract_error(response)
            raise APIError(message, response.status_code)

        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise APIError("API вернул некорректный ответ.", response.status_code) from exc

    @staticmethod
    def _extract_error(response: requests.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            return f"Ошибка API (HTTP {response.status_code})."
        detail = payload.get("detail") if isinstance(payload, dict) else payload
        if isinstance(detail, str):
            return detail
        if isinstance(detail, list):
            messages = []
            for item in detail:
                if isinstance(item, dict):
                    messages.append(str(item.get("msg") or item))
                else:
                    messages.append(str(item))
            return "; ".join(messages) or f"Ошибка API (HTTP {response.status_code})."
        return f"Ошибка API (HTTP {response.status_code})."

    # ------------------------------------------------------------------ health
    def health(self) -> dict:
        return self._request("GET", "/health", timeout=8)

    # ---------------------------------------------------------------- receipts
    def upload_receipt(
        self,
        data: bytes,
        filename: str,
        content_type: str = "image/png",
        store_hint: str | None = None,
    ) -> dict:
        files = {"file": (filename, data, content_type)}
        form = {"store_hint": store_hint} if store_hint else None
        return self._request(
            "POST",
            "/receipts/upload",
            files=files,
            data=form,
            timeout=(10, 240),
        )

    def list_receipts(self, **params: Any) -> dict:
        clean = {key: value for key, value in params.items() if value not in (None, "")}
        return self._request("GET", "/receipts", params=clean)

    def get_receipt(self, receipt_id: int) -> dict:
        return self._request("GET", f"/receipts/{receipt_id}")

    def create_receipt(self, payload: dict, force: bool = False) -> dict:
        params = {"force": "true"} if force else None
        return self._request("POST", "/receipts", json=payload, params=params)

    def update_receipt(self, receipt_id: int, payload: dict) -> dict:
        return self._request("PUT", f"/receipts/{receipt_id}", json=payload)

    def delete_receipt(self, receipt_id: int) -> None:
        self._request("DELETE", f"/receipts/{receipt_id}")

    def reprocess_receipt(self, receipt_id: int) -> dict:
        return self._request("POST", f"/receipts/{receipt_id}/reprocess", timeout=(10, 240))

    # --------------------------------------------------------------- analytics
    def summary(self) -> dict:
        return self._request("GET", "/analytics/summary")

    def categories(self, **params: Any) -> list[dict]:
        clean = {key: value for key, value in params.items() if value is not None}
        return self._request("GET", "/analytics/categories", params=clean)

    def monthly(self, months: int = 12) -> list[dict]:
        return self._request("GET", "/analytics/monthly", params={"months": months})

    def daily(self, days: int = 30) -> list[dict]:
        return self._request("GET", "/analytics/daily", params={"days": days})

    def top_purchases(self, limit: int = 5) -> list[dict]:
        return self._request("GET", "/analytics/top", params={"limit": limit})

    # ------------------------------------------------------------------ budget
    def get_budget(self, year: int, month: int) -> dict:
        return self._request("GET", "/budget", params={"year": year, "month": month})

    def set_budget(self, year: int, month: int, limit_amount: str) -> dict:
        return self._request(
            "POST",
            "/budget",
            json={"year": year, "month": month, "limit_amount": limit_amount},
        )

    # ------------------------------------------------------------------ prices
    def products(self, query: str | None = None) -> list[dict]:
        params = {"q": query} if query else None
        return self._request("GET", "/prices/products", params=params)

    def price_history(
        self,
        normalized_name: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict:
        params: dict[str, Any] = {"normalized_name": normalized_name}
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to
        return self._request("GET", "/prices/history", params=params)
