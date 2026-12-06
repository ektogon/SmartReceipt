"""Editable receipt items table used on the upload and history pages."""

from __future__ import annotations

import math
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from utils.categories import CATEGORIES  # noqa: E402

COLUMNS = ["Название", "Кол-во", "Цена, ₽", "Сумма, ₽", "Категория"]


def _float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        result = float(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return None
    return None if math.isnan(result) else result


def items_dataframe(items: list[dict]) -> pd.DataFrame:
    rows = []
    for item in items or []:
        rows.append(
            {
                "Название": item.get("product_name") or "",
                "Кол-во": _float(item.get("quantity")) or 1.0,
                "Цена, ₽": _float(item.get("unit_price")) or 0.0,
                "Сумма, ₽": _float(item.get("total_price")) or 0.0,
                "Категория": item.get("category") or "Прочее",
            }
        )
    if not rows:
        rows.append({"Название": "", "Кол-во": 1.0, "Цена, ₽": 0.0, "Сумма, ₽": 0.0, "Категория": "Прочее"})
    return pd.DataFrame(rows, columns=COLUMNS)


def render_items_editor(items: list[dict], key: str) -> pd.DataFrame:
    return st.data_editor(
        items_dataframe(items),
        key=key,
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        column_config={
            "Название": st.column_config.TextColumn("Название", required=True, max_chars=300),
            "Кол-во": st.column_config.NumberColumn(
                "Кол-во", min_value=0.001, step=0.1, format="%.3f"
            ),
            "Цена, ₽": st.column_config.NumberColumn(
                "Цена, ₽", min_value=0.0, step=1.0, format="%.2f"
            ),
            "Сумма, ₽": st.column_config.NumberColumn(
                "Сумма, ₽", min_value=0.0, step=1.0, format="%.2f"
            ),
            "Категория": st.column_config.SelectboxColumn(
                "Категория", options=list(CATEGORIES), required=True
            ),
        },
    )


def items_to_payload(edited: pd.DataFrame, original: list[dict] | None = None) -> list[dict]:
    payload: list[dict] = []
    original = original or []
    for index, row in enumerate(edited.to_dict("records")):
        name = str(row.get("Название") or "").strip()
        if not name:
            continue
        quantity = _float(row.get("Кол-во"))
        if quantity is None or quantity <= 0:
            quantity = 1.0
        unit = _float(row.get("Цена, ₽"))
        total = _float(row.get("Сумма, ₽"))
        if total is None and unit is not None:
            total = round(quantity * unit, 2)
        if unit is None and total is not None and quantity > 0:
            unit = round(total / quantity, 2)
        category = str(row.get("Категория") or "Прочее")
        confidence = None
        if index < len(original):
            previous = original[index]
            if previous.get("category") == category:
                confidence = previous.get("category_confidence")
        if confidence is None and category != "Прочее":
            confidence = 1.0
        payload.append(
            {
                "product_name": name,
                "quantity": f"{quantity:.3f}",
                "unit_price": None if unit is None else f"{unit:.2f}",
                "total_price": None if total is None else f"{total:.2f}",
                "category": category,
                "category_confidence": confidence,
            }
        )
    return payload


def items_sum(items: list[dict]) -> Decimal:
    total = Decimal("0")
    for item in items:
        value = item.get("total_price")
        if value is not None:
            try:
                total += Decimal(str(value))
            except InvalidOperation:
                continue
    return total
