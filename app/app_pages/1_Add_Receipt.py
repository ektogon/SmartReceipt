from __future__ import annotations

import hashlib
from datetime import date, time
from decimal import Decimal, InvalidOperation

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

api = setup_page("Добавить чек")

st.title("Добавить чек")
st.caption(
    "Загрузите фотографию чека. Система распознает текст, предложит магазин, "
    "дату, сумму и товары. Проверьте данные перед сохранением."
)

if "saved_message" in st.session_state:
    st.success(st.session_state.pop("saved_message"))
    st.page_link("app_pages/2_Receipt_History.py", label="Открыть историю чеков →")

uploaded = st.file_uploader(
    "Фотография чека",
    type=["jpg", "jpeg", "png"],
    help="JPG, JPEG или PNG. Чем чётче фото, тем выше качество распознавания.",
)
st.caption("JPG или PNG, до 10 МБ. Файл можно перетащить в область выше.")

data: bytes | None = None
if uploaded is not None:
    data = uploaded.getvalue()
    file_hash = hashlib.sha256(data).hexdigest()
    if st.session_state.get("uploaded_hash") != file_hash:
        st.session_state["uploaded_hash"] = file_hash
        st.session_state.pop("draft", None)
        st.session_state.pop("draft_nonce", None)

    left, right = st.columns([1, 1])
    with left:
        st.image(data, caption=uploaded.name, width="stretch")
    with right:
        st.markdown("### Перед распознаванием")
        st.markdown(
            "- Убедитесь, что чек целиком попал в кадр.\n"
            "- Избегайте бликов и сильных наклонов.\n"
            "- Поддерживаются чеки на русском языке.\n"
            f"- Размер файла: **{len(data) / 1024:.0f} КБ**."
        )
        recognize = st.button("Распознать чек", type="primary", width="stretch")
        if recognize:
            with st.spinner("Распознаём текст и разбираем чек… Это может занять до минуты."):
                try:
                    result = api.upload_receipt(
                        data,
                        uploaded.name,
                        uploaded.type or "image/png",
                    )
                except APIError as exc:
                    show_api_error(exc)
                else:
                    st.session_state["draft"] = result
                    st.session_state["draft_nonce"] = st.session_state.get("draft_nonce", 0) + 1
                    st.rerun()
else:
    st.info("Выберите фотографию чека, чтобы начать.")

payload = st.session_state.get("draft")
if payload:
    draft = payload["draft"]
    duplicates = payload.get("duplicates") or []
    nonce = st.session_state.get("draft_nonce", 0)
    st.divider()

    header_left, header_right = st.columns([3, 1])
    with header_left:
        st.subheader("Результат распознавания")
        st.badge(status_label(draft["status"]), color="gray")
        st.caption(
            f"OCR: {draft['ocr_engine']}, уверенность {draft['ocr_confidence']:.0%}, "
            f"{draft['ocr_duration_ms']} мс"
        )
    with header_right:
        st.caption(f"Итог распознан: {format_money(draft['total_amount'])}")

    for warning in draft.get("warnings") or []:
        st.warning(warning)

    for duplicate in duplicates:
        label = "Точный дубликат" if duplicate["kind"] == "exact" else "Вероятный дубликат"
        when = (
            f"от {format_date(duplicate['purchase_date'])}"
            if duplicate.get("purchase_date")
            else "без даты"
        )
        text = (
            f"{label}: чек #{duplicate['receipt_id']} {when}, "
            f"{format_money(duplicate['total_amount'])}, "
            f"магазин «{duplicate['store_name'] or 'не указан'}». "
            + "; ".join(duplicate.get("reasons") or [])
        )
        if duplicate["kind"] == "exact":
            st.error(text)
        else:
            st.warning(text)

    with st.expander("Показать распознанный текст"):
        st.code(draft.get("raw_text") or "", language=None)

    st.subheader("Данные чека")
    store_name = st.text_input(
        "Магазин",
        value=draft.get("store_name") or "",
        key=f"add_store_{nonce}",
    )

    col_date, col_unknown, col_total = st.columns(3)
    default_date = parse_date(draft.get("purchase_date")) or date.today()
    purchase_date = col_date.date_input(
        "Дата покупки",
        value=default_date,
        format="DD.MM.YYYY",
        key=f"add_date_{nonce}",
    )

    col_unknown.caption("\u00a0")
    time_unknown = col_unknown.checkbox(
        "Время не указано",
        value=draft.get("purchase_time") is None,
        key=f"add_time_unknown_{nonce}",
    )
    default_time = (
        time.fromisoformat(draft["purchase_time"])
        if draft.get("purchase_time")
        else time(0, 0)
    )

    try:
        default_total = float(Decimal(str(draft.get("total_amount") or "0")))
    except (InvalidOperation, ValueError):
        default_total = 0.0
    total_amount = col_total.number_input(
        "Итоговая сумма, ₽",
        min_value=0.0,
        value=default_total,
        step=10.0,
        format="%.2f",
        key=f"add_total_{nonce}",
    )
    if time_unknown:
        purchase_time = default_time
    else:
        purchase_time = st.columns(3)[1].time_input(
            "Время", value=default_time, key=f"add_time_{nonce}"
        )

    st.subheader("Товарные позиции")
    st.caption(
        "Проверьте названия, количество и цены. Категорию можно изменить вручную. "
        "Пустые строки не сохраняются."
    )
    edited = render_items_editor(draft.get("items") or [], key=f"add_items_{nonce}")
    items = items_to_payload(edited, draft.get("items") or [])
    computed_total = items_sum(items)

    if items and abs(computed_total - Decimal(str(total_amount))) > Decimal("1.00"):
        st.warning(
            f"Сумма позиций ({format_money(computed_total)}) отличается от итога "
            f"({format_money(total_amount)}). Проверьте данные или измените итог."
        )

    duplicate_confirmed = True
    if duplicates:
        duplicate_confirmed = st.checkbox(
            "Подтверждаю сохранение, несмотря на возможный дубликат",
            key=f"add_dup_confirm_{nonce}",
        )

    action_col, reset_col = st.columns([2, 1])
    if action_col.button("Сохранить чек", type="primary", width="stretch"):
        if not store_name.strip():
            st.error("Укажите название магазина.")
        elif not items and total_amount <= 0:
            st.error("Добавьте хотя бы одну позицию или укажите итоговую сумму.")
        elif duplicates and not duplicate_confirmed:
            st.error("Подтвердите сохранение возможного дубликата или измените данные.")
        else:
            create_payload = {
                "store_name": store_name.strip(),
                "purchase_date": purchase_date.isoformat(),
                "purchase_time": None if time_unknown else purchase_time.isoformat(),
                "total_amount": f"{total_amount:.2f}",
                "currency": "RUB",
                "image_hash": draft["image_hash"],
                "original_filename": draft["original_filename"],
                "raw_ocr_text": draft.get("raw_text"),
                "ocr_confidence": draft.get("ocr_confidence"),
                "parse_status": draft["status"],
                "items": items,
            }
            try:
                created = api.create_receipt(create_payload, force=bool(duplicates))
            except APIError as exc:
                show_api_error(exc)
            else:
                st.session_state.pop("draft", None)
                st.session_state.pop("draft_nonce", None)
                st.session_state.pop("uploaded_hash", None)
                st.session_state["saved_message"] = (
                    f"Чек #{created['id']} сохранён: {format_money(created['total_amount'])}, "
                    f"позиций — {len(created['items'])}."
                )
                st.rerun()

    if reset_col.button("Сбросить", width="stretch"):
        st.session_state.pop("draft", None)
        st.session_state.pop("draft_nonce", None)
        st.rerun()

st.divider()
st.caption(
    "Совет: если OCR ошибся в названии магазина или товара, исправьте поле вручную — "
    "исправления сохраняются в базе и учитываются в аналитике."
)
