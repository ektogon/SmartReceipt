"""Streamlit entrypoint with explicit Russian navigation.

Every page is registered here with a Russian title and icon. Without this,
Streamlit derives sidebar labels from English file names ("Add Receipt",
"Receipt History", ...), which does not match the Russian interface.
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(
    page_title="SmartReceipt AI",
    page_icon=":material/receipt_long:",
    layout="wide",
    initial_sidebar_state="auto",
)

PAGES = [
    st.Page("app_pages/0_Home.py", title="Главная", default=True),
    st.Page("app_pages/1_Add_Receipt.py", title="Добавить чек"),
    st.Page("app_pages/2_Receipt_History.py", title="История чеков"),
    st.Page("app_pages/3_Analytics.py", title="Аналитика"),
    st.Page("app_pages/4_Budget.py", title="Бюджет"),
    st.Page("app_pages/5_Price_Tracking.py", title="Динамика цен"),
]

st.navigation(PAGES).run()
