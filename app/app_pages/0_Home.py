from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from common import (
    format_date,
    format_money,
    format_percent,
    service_label,
    setup_page,
    show_api_error,
)
from api_client import APIError
from components.charts import category_pie, monthly_bar

api = setup_page("Главная")

st.markdown(
    """
<div class="sr-hero">
  <h1>SmartReceipt AI</h1>
  <p>Загрузите фотографию кассового чека — система распознает русский текст,
  извлечёт магазин, дату, товары и суммы, назначит категории и покажет,
  куда уходят деньги.</p>
</div>
""",
    unsafe_allow_html=True,
)

try:
    health = api.health()
    summary = api.summary()
    categories = api.categories()
    monthly = api.monthly(months=6)
    recent = api.list_receipts(limit=5)
    budget = api.get_budget(date.today().year, date.today().month)
except APIError as exc:
    show_api_error(exc)
    st.markdown("### Как запустить локально")
    st.code(
        "uvicorn api.main:app --reload\n"
        "streamlit run app/streamlit_app.py",
        language="bash",
    )
    st.caption(
        "API должен быть доступен по адресу из переменной SMARTRECEIPT_API_URL "
        "(по умолчанию http://localhost:8000)."
    )
    st.page_link("app_pages/1_Add_Receipt.py", label="Добавить чек →")
    st.stop()

st.caption(
    f"API: {service_label(health.get('status'))} · OCR: {service_label(health.get('ocr_backend'))} · "
    f"категоризация: {service_label(health.get('categorizer'))}"
)

with st.container(key="home_metrics"):
    metrics = st.columns(5)
    metrics[0].metric("Всего расходов", format_money(summary["all_time_total"]))
    metrics[1].metric("Сегодня", format_money(summary["today_total"]))
    metrics[2].metric("За 7 дней", format_money(summary["week_total"]))
    metrics[3].metric("За месяц", format_money(summary["month_total"]))
    metrics[4].metric("Средний чек", format_money(summary["average_receipt"]))

st.divider()

with st.container(key="home_split"):
    left, right = st.columns([3, 2])
    with left:
        st.subheader("Расходы по категориям")
        if categories:
            st.plotly_chart(category_pie(categories), width="stretch")
        else:
            st.info("Категории появятся после добавления первого чека с товарами.")

    with right:
        st.subheader("Бюджет текущего месяца")
        if budget["status"] == "not_set":
            st.info("Бюджет не установлен.")
        else:
            st.metric(
                "Использовано",
                format_percent(budget["percent_used"] or 0),
            )
            st.caption(f"остаток {format_money(budget['remaining'])}")
            st.progress(
                min(max(float(budget["percent_used"] or 0) / 100, 0.0), 1.0),
                text=f"{format_money(budget['spent'])} из {format_money(budget['limit_amount'])}",
            )
            if budget["status"] == "exceeded":
                st.error("Бюджет превышен.")
            elif budget["status"] == "warning":
                st.warning("Использовано больше 80% бюджета.")
        st.page_link("app_pages/4_Budget.py", label="Настроить бюджет →")

        st.subheader("Быстрые действия")
        st.page_link("app_pages/1_Add_Receipt.py", label="Добавить чек")
        st.page_link("app_pages/2_Receipt_History.py", label="История чеков")
        st.page_link("app_pages/3_Analytics.py", label="Аналитика")
        st.page_link("app_pages/5_Price_Tracking.py", label="Динамика цен")

st.divider()
st.subheader("Последние чеки")
receipts = recent.get("items") or []
if not receipts:
    st.info("Чеков пока нет. Начните с загрузки фотографии.")
    st.page_link("app_pages/1_Add_Receipt.py", label="Добавить первый чек →")
else:
    table = pd.DataFrame(
        [
            {
                "Дата": format_date(receipt["purchase_date"]),
                "Магазин": receipt["store_name"] or "—",
                "Сумма": format_money(receipt["total_amount"]),
            }
            for receipt in receipts
        ]
    )
    st.dataframe(table, hide_index=True, width="stretch")
    st.page_link("app_pages/2_Receipt_History.py", label="Вся история →")

st.subheader("Расходы за последние 6 месяцев")
st.plotly_chart(monthly_bar(monthly), width="stretch")

st.divider()
st.caption(
    "SmartReceipt AI — учебный проект. Один пользователь, без авторизации. "
    "Данные хранятся в SQLite; секреты и база не попадают в Git."
)
