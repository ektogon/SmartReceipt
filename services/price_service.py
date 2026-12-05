"""Price history across receipts and stores.

Products are grouped by their normalised name. Approximate matches are only
reported as suggestions and are never merged automatically.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.models import Receipt, ReceiptItem
from utils.text import normalize_product_name, similarity


class PriceService:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_products(self, query: str | None = None, limit: int = 200) -> list[dict]:
        limit = max(1, min(limit, 1000))
        stmt = (
            select(
                ReceiptItem.normalized_name,
                func.max(ReceiptItem.product_name),
                func.count(ReceiptItem.id),
                func.min(ReceiptItem.unit_price),
                func.max(ReceiptItem.unit_price),
                func.max(Receipt.purchase_date),
            )
            .join(Receipt, ReceiptItem.receipt_id == Receipt.id)
            .where(ReceiptItem.normalized_name != "", ReceiptItem.unit_price.is_not(None))
            .group_by(ReceiptItem.normalized_name)
            .order_by(func.count(ReceiptItem.id).desc())
            .limit(limit)
        )
        if query:
            pattern = f"%{normalize_product_name(query)}%"
            stmt = stmt.where(
                (ReceiptItem.normalized_name.ilike(pattern))
                | (ReceiptItem.product_name.ilike(f"%{query.strip()}%"))
            )

        rows = self.session.execute(stmt).all()
        return [
            {
                "normalized_name": normalized,
                "display_name": display_name,
                "observations": int(observations),
                "min_price": int(min_price) if min_price is not None else None,
                "max_price": int(max_price) if max_price is not None else None,
                "last_date": last_date,
            }
            for normalized, display_name, observations, min_price, max_price, last_date in rows
        ]

    def history(
        self,
        normalized_name: str,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict:
        key = normalize_product_name(normalized_name)
        if not key:
            return self._empty(key)

        stmt = (
            select(ReceiptItem, Receipt)
            .join(Receipt, ReceiptItem.receipt_id == Receipt.id)
            .where(
                ReceiptItem.normalized_name == key,
                ReceiptItem.unit_price.is_not(None),
                Receipt.purchase_date.is_not(None),
            )
            .order_by(Receipt.purchase_date.asc(), Receipt.id.asc())
        )
        if date_from is not None:
            stmt = stmt.where(Receipt.purchase_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Receipt.purchase_date <= date_to)

        rows = self.session.execute(stmt).all()
        if not rows:
            return self._empty(key)

        points = []
        for item, receipt in rows:
            points.append(
                {
                    "date": receipt.purchase_date,
                    "store_name": receipt.store_name,
                    "product_name": item.product_name,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "total_price": item.total_price,
                    "receipt_id": receipt.id,
                }
            )

        prices = [point["unit_price"] for point in points if point["unit_price"] is not None]
        min_price = min(prices)
        max_price = max(prices)
        average = int(
            (Decimal(sum(prices)) / Decimal(len(prices))).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        first_price = points[0]["unit_price"]
        last_price = points[-1]["unit_price"]
        change_percent = None
        if first_price:
            change_percent = (
                (Decimal(last_price - first_price) / Decimal(first_price) * 100).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                )
            )

        by_store_map: dict[str, list[int]] = defaultdict(list)
        for point in points:
            store = point["store_name"] or "Магазин не указан"
            by_store_map[store].append(point["unit_price"])

        by_store = []
        for store, store_prices in by_store_map.items():
            by_store.append(
                {
                    "store_name": store,
                    "observations": len(store_prices),
                    "min_price": min(store_prices),
                    "max_price": max(store_prices),
                    "average_price": int(
                        (Decimal(sum(store_prices)) / Decimal(len(store_prices))).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP
                        )
                    ),
                }
            )
        by_store.sort(key=lambda row: row["average_price"])

        return {
            "normalized_name": key,
            "display_name": points[-1]["product_name"],
            "observations": len(points),
            "min_price": min_price,
            "max_price": max_price,
            "average_price": average,
            "first_price": first_price,
            "last_price": last_price,
            "change_percent": change_percent,
            "first_date": points[0]["date"],
            "last_date": points[-1]["date"],
            "points": points,
            "by_store": by_store,
            "similar_names": self.similar_names(key),
        }

    def similar_names(self, key: str, threshold: float = 0.9, limit: int = 5) -> list[dict]:
        names = self.session.execute(
            select(ReceiptItem.normalized_name).distinct().limit(500)
        ).scalars()
        matches = []
        for name in names:
            if not name or name == key:
                continue
            score = similarity(key, name)
            if score >= threshold:
                matches.append({"normalized_name": name, "similarity": round(score, 3)})
        matches.sort(key=lambda row: row["similarity"], reverse=True)
        return matches[:limit]

    @staticmethod
    def _empty(key: str) -> dict:
        return {
            "normalized_name": key,
            "display_name": None,
            "observations": 0,
            "min_price": None,
            "max_price": None,
            "average_price": None,
            "first_price": None,
            "last_price": None,
            "change_percent": None,
            "first_date": None,
            "last_date": None,
            "points": [],
            "by_store": [],
            "similar_names": [],
        }
