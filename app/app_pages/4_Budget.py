from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, InvalidOperation

import pandas as pd
import streamlit as st

from common import format_date, format_money, format_percent, setup_page, show_api_error
from api_client import APIError

api = setup_page("Бюджет")

st.title("Месячный бюджет")
st.caption("Лимит расходов на месяц, остаток и предупреждения при 80% и превышении.")

today = date.today()
month_names = [
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
]

col_year, col_month = st.columns(2)
years = list(range(today.year - 2, today.year + 2))
year = col_year.selectbox("Год", years, index=years.index(today.year), key="budget_year")
month = col_month.selectbox(
    "Месяц",
    list(range(1, 13)),
    index=today.month - 1,
    format_func=lambda value: month_names[value - 1],
    key="budget_month",
)

try:
    budget = api.get_budget(year, month)
except APIError as exc:
    show_api_error(exc)
    st.stop()

if "budget_message" in st.session_state:
    st.success(st.session_state.pop("budget_message"))

st.subheader(f"{month_names[month - 1]} {year}")
with st.container(key="budget_metrics"):
    metrics = st.columns(4)
    metrics[0].metric("Лимит", format_money(budget["limit_amount"]))
    metrics[1].metric("Потрачено", format_money(budget["spent"]))
    metrics[2].metric("Остаток", format_money(budget["remaining"]))
    metrics[3].metric("Использовано", format_percent(budget["percent_used"]))

if budget["status"] == "not_set":
    st.info("Бюджет на этот месяц ещё не установлен. Задайте лимит ниже.")
elif budget["status"] == "exceeded":
    st.error(
        f"Бюджет превышен на {format_money(abs(budget['remaining']))}. "
        "Проверьте расходы за месяц."
    )
elif budget["status"] == "warning":
    st.warning(
        f"Использовано {format_percent(budget['percent_used'])} бюджета. "
        "До лимита осталось меньше 20%."
    )
else:
    st.success("Расходы в пределах бюджета.")

if budget["limit_amount"]:
    percent = min(max(float(budget["percent_used"] or 0) / 100, 0.0), 1.0)
    st.progress(percent, text=f"Использовано {format_percent(budget['percent_used'] or 0)}")
else:
    st.progress(0.0, text="Лимит не установлен")

st.caption(f"Чеков за месяц: {budget['receipts_count']}")

with st.form("budget_form"):
    st.subheader("Установить лимит")
    try:
        current_limit = float(Decimal(str(budget["limit_amount"] or "0")))
    except (InvalidOperation, ValueError):
        current_limit = 0.0
    limit_amount = st.number_input(
        "Лимит на месяц, ₽",
        min_value=0.0,
        value=current_limit,
        step=500.0,
        format="%.2f",
        help="Бюджет сохраняется в SQLite и не сбрасывается при перезапуске приложения.",
    )
    submitted = st.form_submit_button("Сохранить бюджет", type="primary")
    if submitted:
        try:
            api.set_budget(year, month, f"{limit_amount:.2f}")
        except APIError as exc:
            show_api_error(exc)
        else:
            st.session_state["budget_message"] = "Бюджет сохранён."
            st.rerun()

st.divider()
st.subheader("Чеки за выбранный месяц")
first_day = date(year, month, 1)
last_day = date(year, month, calendar.monthrange(year, month)[1])
try:
    listing = api.list_receipts(
        date_from=first_day.isoformat(),
        date_to=last_day.isoformat(),
        limit=100,
    )
except APIError as exc:
    show_api_error(exc)
else:
    receipts = listing.get("items") or []
    if not receipts:
        st.info("За этот месяц чеков нет.")
    else:
        table = pd.DataFrame(
            [
                {
                    "Дата": format_date(receipt["purchase_date"]),
                    "Магазин": receipt["store_name"] or "—",
                    "Сумма": format_money(receipt["total_amount"]),
                    "Позиций": receipt["item_count"],
                }
                for receipt in receipts
            ]
        )
        st.dataframe(table, hide_index=True, width="stretch")
        st.caption(f"Показано чеков: {len(receipts)} из {listing.get('total', len(receipts))}.")
