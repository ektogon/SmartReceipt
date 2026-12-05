from __future__ import annotations

import pandas as pd
import streamlit as st

from common import format_date, format_money, format_percent, setup_page, show_api_error
from api_client import APIError
from components.charts import price_line, store_price_bar

api = setup_page("Динамика цен")

st.title("Динамика цен")
st.caption(
    "История цены товара по датам и магазинам. Похожие названия показываются как "
    "подсказки и не объединяются автоматически."
)

try:
    products = api.products()
except APIError as exc:
    show_api_error(exc)
    st.stop()

if not products:
    st.info("Нет товаров с ценами. Добавьте чеки — цены появятся автоматически.")
    st.page_link("app_pages/1_Add_Receipt.py", label="Добавить чек →")
    st.stop()

search = st.text_input("Поиск товара", placeholder="Например, молоко", key="price_search")
if search:
    try:
        products = api.products(search)
    except APIError as exc:
        show_api_error(exc)
        products = []

if not products:
    st.info("По запросу ничего не найдено. Измените поиск.")
    st.stop()

by_key = {row["normalized_name"]: row for row in products}
keys = list(by_key.keys())
if st.session_state.get("price_product") not in keys:
    st.session_state.pop("price_product", None)

selected_key = st.selectbox(
    "Товар",
    options=keys,
    format_func=lambda key: (
        f"{by_key[key]['display_name'] or key} · "
        f"наблюдений: {by_key[key]['observations']} · "
        f"{format_money(by_key[key]['min_price'])}–{format_money(by_key[key]['max_price'])}"
    ),
    key="price_product",
)

col_from, col_to = st.columns(2)
date_from = col_from.date_input("С даты", value=None, format="DD.MM.YYYY", key="price_from")
date_to = col_to.date_input("По дату", value=None, format="DD.MM.YYYY", key="price_to")

try:
    history = api.price_history(
        selected_key,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
    )
except APIError as exc:
    show_api_error(exc)
    st.stop()

if not history.get("points"):
    st.info("За выбранный период данных о цене нет.")
    st.stop()

st.subheader(history["display_name"] or selected_key)
with st.container(key="price_metrics"):
    metrics = st.columns(5)
    metrics[0].metric("Минимум", format_money(history["min_price"]))
    metrics[1].metric("Максимум", format_money(history["max_price"]))
    metrics[2].metric("Средняя", format_money(history["average_price"]))
    metrics[3].metric("Последняя", format_money(history["last_price"]))
    change = history.get("change_percent")
    if change is None:
        metrics[4].metric("Изменение", "—")
    else:
        metrics[4].metric("Изменение", format_percent(change, signed=True))

st.caption(
    f"Наблюдений: {history['observations']} · "
    f"Период: {format_date(history['first_date'])} — {format_date(history['last_date'])}"
)

st.plotly_chart(price_line(history["points"]), width="stretch")

with st.container(key="price_split"):
    chart_col, table_col = st.columns([3, 2])
    with chart_col:
        st.subheader("Сравнение по магазинам")
        if history["by_store"]:
            st.plotly_chart(store_price_bar(history["by_store"]), width="stretch")
    with table_col:
        st.subheader("Средняя цена по магазинам")
        store_rows = pd.DataFrame(
            [
                {
                    "Магазин": row["store_name"],
                    "Средняя": format_money(row["average_price"]),
                    "Мин.": format_money(row["min_price"]),
                    "Макс.": format_money(row["max_price"]),
                    "Наблюдений": row["observations"],
                }
                for row in history["by_store"]
            ]
        )
        st.dataframe(store_rows, hide_index=True, width="stretch")

st.subheader("История покупок")
points_rows = pd.DataFrame(
    [
        {
            "Дата": format_date(point["date"]),
            "Магазин": point["store_name"] or "—",
            "Товар": point["product_name"],
            "Кол-во": float(point["quantity"]),
            "Цена": format_money(point["unit_price"]),
            "Сумма": format_money(point["total_price"]),
            "Чек": f"#{point['receipt_id']}",
        }
        for point in reversed(history["points"])
    ]
)
st.dataframe(points_rows, hide_index=True, width="stretch")

similar = history.get("similar_names") or []
if similar:
    st.divider()
    st.warning(
        "Найдены похожие названия. Они не объединены с выбранным товаром, "
        "потому что совпадение приблизительное. Откройте нужное название отдельно."
    )
    similar_options = [row["normalized_name"] for row in similar]
    selected_similar = st.selectbox(
        "Похожие названия",
        options=similar_options,
        format_func=lambda key: (
            f"{key} · совпадение "
            f"{next(row['similarity'] for row in similar if row['normalized_name'] == key):.0%}"
        ),
        key="price_similar",
    )

    def _open_similar(key: str) -> None:
        # Callback runs before widgets are instantiated, so it is safe to
        # update the selectbox/text-input state here.
        st.session_state["price_product"] = key
        st.session_state["price_search"] = ""

    st.button(
        "Открыть историю похожего товара",
        on_click=_open_similar,
        args=(selected_similar,),
    )

st.caption(
    "Цена за единицу берётся из сохранённых чеков. Если товар покупался в разной "
    "фасовке, цена за единицу может быть несопоставима — проверяйте название."
)
