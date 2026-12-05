from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

import pandas as pd
import streamlit as st

from common import format_date, format_money, format_percent, setup_page, show_api_error
from api_client import APIError
from components.charts import (
    category_pie,
    daily_line,
    monthly_bar,
    monthly_change_bar,
)

api = setup_page("Аналитика")

st.title("Аналитика расходов")
st.caption("Сводка, категории, динамика по дням и месяцам, самые дорогие покупки.")

try:
    summary = api.summary()
    categories = api.categories()
    monthly = api.monthly(months=12)
    daily = api.daily(days=30)
    top = api.top_purchases(limit=5)
except APIError as exc:
    show_api_error(exc)
    st.stop()

with st.container(key="analytics_metrics"):
    metric_cols = st.columns(5)
    metric_cols[0].metric("Всего расходов", format_money(summary["all_time_total"]))
    metric_cols[1].metric("Сегодня", format_money(summary["today_total"]))
    metric_cols[2].metric("За 7 дней", format_money(summary["week_total"]))
    metric_cols[3].metric("За месяц", format_money(summary["month_total"]))
    metric_cols[4].metric("Средний чек", format_money(summary["average_receipt"]))

st.caption(
    f"Чеков всего: {summary['all_time_count']} · "
    f"за сегодня: {summary['today_count']} · "
    f"за 7 дней: {summary['week_count']} · "
    f"за месяц: {summary['month_count']} · "
    f"без даты: {summary['receipts_without_date']}"
)

if summary["all_time_count"] == 0:
    st.info("Пока нет сохранённых чеков. Добавьте первый чек, чтобы увидеть аналитику.")
    st.page_link("app_pages/1_Add_Receipt.py", label="Добавить чек →")
    st.stop()

overview_tab, months_tab, days_tab, top_tab = st.tabs(
    ["Категории", "Месяцы", "По дням", "Топ покупок"]
)

with overview_tab:
    st.subheader("Распределение расходов по категориям")
    with st.expander("Период для категорий", expanded=False):
        col_from, col_to = st.columns(2)
        date_from = col_from.date_input(
            "С даты", value=None, format="DD.MM.YYYY", key="cat_from"
        )
        date_to = col_to.date_input(
            "По дату", value=None, format="DD.MM.YYYY", key="cat_to"
        )
    if date_from or date_to:
        try:
            categories = api.categories(
                date_from=date_from.isoformat() if date_from else None,
                date_to=date_to.isoformat() if date_to else None,
            )
        except APIError as exc:
            show_api_error(exc)
            categories = []

    if not categories:
        st.info("Нет товарных позиций с категориями за выбранный период.")
    else:
        with st.container(key="analytics_split"):
            chart_col, table_col = st.columns([3, 2])
            with chart_col:
                st.plotly_chart(category_pie(categories), width="stretch")
            with table_col:
                rows = pd.DataFrame(
                    [
                        {
                            "Категория": row["category"],
                            "Сумма": format_money(row["total"]),
                            "Доля": format_percent(row["percent"]),
                            "Позиций": row["items_count"],
                        }
                        for row in categories
                    ]
                )
                st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(
            "Категории считаются по сумме товарных позиций. Если в чеке есть скидка, "
            "сумма категорий может отличаться от итога чека."
        )

with months_tab:
    st.subheader("Расходы по месяцам")
    st.plotly_chart(monthly_bar(monthly), width="stretch")

    month_rows = []
    previous: Decimal | None = None
    for row in monthly:
        current = Decimal(str(row["total"]))
        change = None
        if previous is not None:
            change = current - previous
        month_rows.append(
            {
                "Месяц": row["label"],
                "Расходы": format_money(current),
                "Чеков": row["count"],
                "Изменение": "—" if change is None else format_money(change, signed=True),
            }
        )
        previous = current
    st.dataframe(pd.DataFrame(month_rows), hide_index=True, width="stretch")

    st.subheader("Изменение расходов к предыдущему месяцу")
    st.plotly_chart(monthly_change_bar(monthly), width="stretch")

with days_tab:
    st.subheader("Последние 30 дней")
    st.plotly_chart(daily_line(daily), width="stretch")
    daily_rows = pd.DataFrame(
        [
            {"Дата": row["label"], "Расходы": format_money(row["total"]), "Чеков": row["count"]}
            for row in reversed(daily)
            if row["count"] > 0
        ]
    )
    if daily_rows.empty:
        st.info("За последние 30 дней покупок не было.")
    else:
        st.dataframe(daily_rows, hide_index=True, width="stretch")

with top_tab:
    st.subheader("Самые дорогие покупки")
    if not top:
        st.info("Нет чеков с итоговой суммой.")
    else:
        top_rows = pd.DataFrame(
            [
                {
                    "ID": row["id"],
                    "Дата": format_date(row["purchase_date"]),
                    "Магазин": row["store_name"] or "—",
                    "Сумма": format_money(row["total_amount"]),
                }
                for row in top
            ]
        )
        st.dataframe(top_rows, hide_index=True, width="stretch")

st.divider()
st.caption(
    f"Период данных: {format_date(summary['first_purchase_date'])} — "
    f"{format_date(summary['last_purchase_date'])}. "
    "Неделя считается как последние 7 дней, месяц — календарный месяц."
)
