"""Shared date, time and total fields for receipt forms."""

from __future__ import annotations

from datetime import date, time
from decimal import Decimal, InvalidOperation

import streamlit as st

from common import parse_date


def render_receipt_fields(
    purchase_date: str | None,
    purchase_time: str | None,
    total_amount: object,
    key_prefix: str,
) -> tuple[date, time, bool, float]:
    """Render the date/time/total row and return the edited values.

    The three primary fields share one row. The time picker appears below the
    date only when ``Время не указано`` is unchecked, so the row stays compact.
    """
    col_date, col_unknown, col_total = st.columns(3, vertical_alignment="bottom")
    default_date = parse_date(purchase_date) or date.today()
    edited_date = col_date.date_input(
        "Дата покупки",
        value=default_date,
        format="DD.MM.YYYY",
        key=f"{key_prefix}_date",
    )
    time_unknown = col_unknown.checkbox(
        "Время не указано",
        value=purchase_time is None,
        key=f"{key_prefix}_time_unknown",
    )
    default_time = time.fromisoformat(purchase_time) if purchase_time else time(0, 0)
    try:
        default_total = float(Decimal(str(total_amount or "0")))
    except (InvalidOperation, ValueError):
        default_total = 0.0
    edited_total = col_total.number_input(
        "Итоговая сумма, ₽",
        min_value=0.0,
        value=default_total,
        step=10.0,
        format="%.2f",
        key=f"{key_prefix}_total",
    )
    if time_unknown:
        edited_time = default_time
    else:
        edited_time = st.columns(3)[0].time_input(
            "Время", value=default_time, key=f"{key_prefix}_time"
        )
    return edited_date, edited_time, time_unknown, edited_total
