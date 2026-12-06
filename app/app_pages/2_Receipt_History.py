from __future__ import annotations

from datetime import date, time
from decimal import Decimal, InvalidOperation

import pandas as pd
import streamlit as st

from common import (
    format_date,
    format_money,
    parse_date,
    setup_page,
    show_api_error,
    status_label,
)
from api_client import APIError
from components.receipt_editor import items_sum, items_to_payload, render_items_editor

api = setup_page("История чеков")

st.title("История чеков")
st.caption("Поиск по магазину и товарам, фильтры по датам и суммам, редактирование и удаление.")

if "history_message" in st.session_state:
    st.success(st.session_state.pop("history_message"))

with st.expander("Фильтры", expanded=True):
    with st.container(key="history_filters"):
        col1, col2, col3, col4, col5 = st.columns(5)
        query = col1.text_input("Магазин или товар", placeholder="Например, молоко")
        date_from = col2.date_input("С даты", value=None, format="DD.MM.YYYY")
        date_to = col3.date_input("По дату", value=None, format="DD.MM.YYYY")
        min_amount = col4.number_input("Мин. сумма, ₽", min_value=0.0, value=None, step=100.0)
        max_amount = col5.number_input("Макс. сумма, ₽", min_value=0.0, value=None, step=100.0)

try:
    listing = api.list_receipts(
        q=query or None,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None,
        min_amount=f"{min_amount:.2f}" if min_amount is not None else None,
        max_amount=f"{max_amount:.2f}" if max_amount is not None else None,
        limit=100,
    )
except APIError as exc:
    show_api_error(exc)
    st.stop()

receipts = listing.get("items") or []
st.markdown(
    f"Найдено чеков: **{listing.get('total', 0)}**"
    + (" (показаны первые 100)" if listing.get("total", 0) > 100 else "")
)

if not receipts:
    st.info("Чеков по выбранным фильтрам нет. Добавьте первый чек на странице «Добавить чек».")
    st.page_link("app_pages/1_Add_Receipt.py", label="Добавить чек →")
    st.stop()

table = pd.DataFrame(
    [
        {
            "Дата": format_date(receipt["purchase_date"]),
            "Магазин": receipt["store_name"] or "—",
            "Сумма": format_money(receipt["total_amount"]),
            "Статус": status_label(receipt["parse_status"], short=True),
        }
        for receipt in receipts
    ]
)
st.dataframe(table, hide_index=True, width="stretch")

by_id = {receipt["id"]: receipt for receipt in receipts}
options = list(by_id.keys())
if st.session_state.get("history_selected") not in options:
    st.session_state.pop("history_selected", None)

selected_id = st.selectbox(
    "Выберите чек для просмотра",
    options=options,
    format_func=lambda receipt_id: (
        f"#{receipt_id} · {format_date(by_id[receipt_id]['purchase_date'], fallback='без даты')} · "
        f"{by_id[receipt_id]['store_name'] or 'магазин не указан'} · "
        f"{format_money(by_id[receipt_id]['total_amount'])}"
    ),
    key="history_selected",
)

try:
    receipt = api.get_receipt(selected_id)
except APIError as exc:
    show_api_error(exc)
    st.stop()

st.divider()
with st.container(key="history_metrics"):
    left, right, third = st.columns(3)
    left.metric("Сумма", format_money(receipt["total_amount"]))
    right.metric("Позиций", len(receipt["items"]))
    third.markdown(f"**{status_label(receipt['parse_status'])}**")
    third.caption(f"OCR: {receipt.get('ocr_confidence') or 0:.0%}")
st.caption(
    f"Магазин: {receipt['store_name'] or 'не указан'} · "
    f"Дата: {format_date(receipt['purchase_date'], fallback='не указана')} · "
    f"Время: {receipt['purchase_time'] or 'не указано'} · "
    f"Файл: {receipt['original_filename'] or '—'}"
)

if receipt.get("raw_ocr_text"):
    with st.expander("Распознанный текст (для отладки)"):
        st.code(receipt["raw_ocr_text"], language=None)

items_table = pd.DataFrame(
    [
        {
            "Товар": item["product_name"],
            "Кол-во": float(item["quantity"]),
            "Цена": format_money(item["unit_price"]),
            "Сумма": format_money(item["total_price"]),
            "Категория": item["category"],
            "Уверенность": (
                f"{item['category_confidence']:.0%}"
                if item.get("category_confidence") is not None
                else "—"
            ),
        }
        for item in receipt["items"]
    ]
)
st.dataframe(items_table, hide_index=True, width="stretch")

edit_tab, delete_tab = st.tabs(["Редактирование", "Удаление"])

with edit_tab:
    st.subheader("Исправить данные")
    store_name = st.text_input("Магазин", value=receipt["store_name"] or "", key=f"hist_store_{selected_id}")

    col_date, col_unknown, col_total = st.columns(3)
    default_date = parse_date(receipt["purchase_date"]) or date.today()
    purchase_date = col_date.date_input(
        "Дата покупки",
        value=default_date,
        format="DD.MM.YYYY",
        key=f"hist_date_{selected_id}",
    )
    col_unknown.caption("\u00a0")
    time_unknown = col_unknown.checkbox(
        "Время не указано",
        value=receipt["purchase_time"] is None,
        key=f"hist_time_unknown_{selected_id}",
    )
    default_time = (
        time.fromisoformat(receipt["purchase_time"])
        if receipt["purchase_time"]
        else time(0, 0)
    )
    try:
        default_total = float(Decimal(str(receipt["total_amount"] or "0")))
    except (InvalidOperation, ValueError):
        default_total = 0.0
    total_amount = col_total.number_input(
        "Итоговая сумма, ₽",
        min_value=0.0,
        value=default_total,
        step=10.0,
        format="%.2f",
        key=f"hist_total_{selected_id}",
    )
    if time_unknown:
        purchase_time = default_time
    else:
        purchase_time = st.columns(3)[1].time_input(
            "Время", value=default_time, key=f"hist_time_{selected_id}"
        )

    edited = render_items_editor(receipt["items"], key=f"hist_items_{selected_id}")
    items = items_to_payload(edited, receipt["items"])
    computed_total = items_sum(items)
    if items and abs(computed_total - Decimal(str(total_amount))) > Decimal("1.00"):
        st.warning(
            f"Сумма позиций ({format_money(computed_total)}) не совпадает с итогом "
            f"({format_money(total_amount)})."
        )

    save_col, reprocess_col = st.columns(2)
    if save_col.button("Сохранить изменения", type="primary", width="stretch"):
        try:
            api.update_receipt(
                selected_id,
                {
                    "store_name": store_name.strip() or None,
                    "purchase_date": purchase_date.isoformat(),
                    "purchase_time": None if time_unknown else purchase_time.isoformat(),
                    "total_amount": f"{total_amount:.2f}",
                    "items": items,
                },
            )
        except APIError as exc:
            show_api_error(exc)
        else:
            st.session_state["history_message"] = "Изменения сохранены."
            st.rerun()

    if reprocess_col.button("Повторно распознать фото", width="stretch"):
        st.caption("Повторное распознавание заменит текущие данные результатом OCR.")
        try:
            api.reprocess_receipt(selected_id)
        except APIError as exc:
            show_api_error(exc)
        else:
            st.session_state["history_message"] = "Чек распознан заново."
            st.rerun()

with delete_tab:
    st.subheader("Удалить чек")
    st.warning(
        "Удаление необратимо: чек и его позиции будут удалены из базы. "
        "Изображение удаляется, если на него больше не ссылается другой чек."
    )
    confirm = st.checkbox(
        f"Я действительно хочу удалить чек #{selected_id}",
        key=f"hist_delete_confirm_{selected_id}",
    )
    if st.button("Удалить чек", type="primary", disabled=not confirm):
        try:
            api.delete_receipt(selected_id)
        except APIError as exc:
            show_api_error(exc)
        else:
            st.session_state.pop("history_selected", None)
            st.session_state["history_message"] = f"Чек #{selected_id} удалён."
            st.rerun()
