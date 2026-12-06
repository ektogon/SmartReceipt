"""Shared Streamlit helpers: page setup, formatting, API access."""

from __future__ import annotations

import os
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api_client import APIError, SmartReceiptAPI  # noqa: E402

CSS = """
<style>
    /* Strict monochrome palette: white surfaces, black text, grey rules. */
    .block-container {padding-top: 2rem; padding-bottom: 3rem; max-width: 1180px;}
    [data-testid="stMetric"] {
        background: #ffffff;
        border: 1px solid #d9d9d9;
        border-radius: 2px;
        padding: 0.85rem 1rem;
    }
    [data-testid="stMetricLabel"] {
        color: #6b6b6b; text-transform: uppercase; letter-spacing: 0.06em;
        font-size: 0.72rem;
    }
    [data-testid="stMetricValue"] {color: #111111;}
    .sr-hero {
        background: #111111;
        color: #ffffff;
        border-radius: 2px;
        padding: 1.7rem 1.8rem;
        margin-bottom: 1.4rem;
    }
    .sr-hero h1 {
        color: #ffffff; margin: 0 0 0.45rem 0; font-size: 2rem;
        letter-spacing: 0.01em;
    }
    .sr-hero p {color: #c7c7c7; margin: 0; max-width: 760px;}
    .sr-muted {color: #6b6b6b; font-size: 0.9rem;}
    .sr-badge {
        display: inline-block; padding: 0.12rem 0.5rem; border-radius: 2px;
        font-size: 0.75rem; font-weight: 600; letter-spacing: 0.03em;
        border: 1px solid #111111; background: #ffffff; color: #111111;
        margin-right: 0.35rem;
    }
    .sr-badge-ok {background: #111111; color: #ffffff;}
    .sr-badge-warn {background: #e5e5e5; color: #111111;}
    .sr-badge-error {background: #ffffff; color: #111111; border-style: dashed;}
    .sr-badge-info {background: #f2f2f2; color: #111111; border-color: #8c8c8c;}
    div[data-testid="stDataFrame"] {border-radius: 2px; border: 1px solid #d9d9d9;}
    /* Streamlit colours alerts green/yellow/red; grey them out. */
    [data-testid="stAlert"] {filter: grayscale(100%);}
    [data-testid="stAlert"] > div {border-radius: 2px; border: 1px solid #d9d9d9;}
    [data-testid="stSidebar"] {border-right: 1px solid #d9d9d9;}
    [data-testid="stSidebarNav"] a {border-radius: 2px;}
    /* Heading anchor icons are hard-coded blue in Streamlit. */
    h1 a, h2 a, h3 a, h4 a, h5 a, h6 a {color: #8c8c8c !important;}
    .stButton button, .stDownloadButton button, .stLinkButton a,
    [data-testid="stFileUploaderDropzone"], [data-testid="stTabs"] button[data-baseweb="tab"] {
        border-radius: 2px;
    }
    .stButton button[kind="primary"] {border: 1px solid #111111;}
    /* Narrow windows: let columns wrap instead of squeezing into unreadable
       cards. Streamlit keeps columns side by side by default, so five metrics
       on a half-screen window become 3+2 (or 2+2+1) instead of 130px slivers. */
    @media (max-width: 1100px) {
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            min-width: 200px;
        }
    }
    /* A four-card budget row would otherwise end with one stretched card. */
    @media (max-width: 900px) {
        .st-key-budget_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            flex: 1 1 calc(50% - 0.5rem);
            min-width: calc(50% - 0.5rem);
        }
        /* Chart + table pairs need the full width on a half-screen window;
           side by side the table columns get clipped. */
        .st-key-home_split [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-analytics_split [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-price_split [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            flex: 1 1 100%;
            min-width: 100%;
        }
    }
    /* On phones five full-width metric cards push the content far below the
       fold, so metric rows stay two per row. Everything else stacks. */
    @media (max-width: 700px) {
        .st-key-home_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-analytics_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-budget_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-price_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"],
        .st-key-history_metrics [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            flex: 0 1 calc(50% - 0.5rem);
            min-width: calc(50% - 0.5rem);
        }
        /* Filters: the search field is full width, dates and amounts pair up. */
        .st-key-history_filters [data-testid="stColumn"]:nth-child(1) {
            flex: 0 1 100%;
            min-width: 100%;
        }
        .st-key-history_filters [data-testid="stColumn"]:not(:nth-child(1)) {
            flex: 1 1 calc(50% - 0.5rem);
            min-width: calc(50% - 0.5rem);
        }
    }
    /* Streamlit's uploader ships English labels; replace them with Russian. */
    [data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] {display: none;}
    [data-testid="stFileUploaderDropzone"] button::after {
        content: "Выбрать файл"; font-weight: 600;
    }
    [data-testid="stFileUploaderDropzoneInstructions"] {display: none;}
    @media (max-width: 640px) {
        .block-container {padding: 0.9rem 0.9rem 2rem;}
        h1 {font-size: 1.65rem; line-height: 1.2;}
        h2 {font-size: 1.3rem;}
        h3 {font-size: 1.1rem;}
        .sr-hero {padding: 1.1rem 1.2rem; border-radius: 14px;}
        .sr-hero h1 {font-size: 1.5rem;}
        .sr-hero p {font-size: 0.95rem;}
        [data-testid="stMetric"] {padding: 0.7rem 0.9rem;}
        [data-testid="stMetricValue"] {
            font-size: 1.45rem; white-space: normal; overflow-wrap: anywhere;
        }
        [data-testid="stMetricLabel"] {font-size: 0.8rem;}
        [data-testid="stTabs"] [data-baseweb="tab-list"] {
            overflow-x: auto; flex-wrap: nowrap; scrollbar-width: none;
        }
        [data-testid="stTabs"] [data-baseweb="tab-list"]::-webkit-scrollbar {display: none;}
        [data-testid="stTabs"] button[data-baseweb="tab"] {
            white-space: nowrap; padding: 0.4rem 0.55rem; font-size: 0.82rem;
        }
        .stButton button, .stDownloadButton button, .stLinkButton a {width: 100%;}
        [data-testid="stPlotlyChart"], [data-testid="stImage"] {max-width: 100%;}
        /* Chart hover toolbars overflow a phone screen and are hard to tap. */
        [data-testid="stElementToolbar"], .modebar-container {display: none !important;}
    }
    @media (max-width: 560px) {
        [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
            min-width: 100%;
        }
    }
</style>
"""


def get_api() -> SmartReceiptAPI:
    if "api_client" not in st.session_state:
        st.session_state.api_client = SmartReceiptAPI()
    return st.session_state.api_client


@st.cache_data(ttl=30, show_spinner=False)
def _cached_health(base_url: str) -> dict:
    return SmartReceiptAPI(base_url).health()


def public_api_url(api: SmartReceiptAPI) -> str:
    """URL for links opened in the user's browser.

    Inside Docker Compose the UI reaches the API at ``http://api:8000``, but
    that name is not resolvable from the host. ``SMARTRECEIPT_API_PUBLIC_URL``
    lets the container show a browser-friendly address instead.
    """
    return os.getenv("SMARTRECEIPT_API_PUBLIC_URL", api.base_url).rstrip("/")


def setup_page(title: str) -> SmartReceiptAPI:
    st.set_page_config(
        page_title=f"{title} · SmartReceipt AI",
        layout="wide",
        initial_sidebar_state="auto",
    )
    st.markdown(CSS, unsafe_allow_html=True)
    api = get_api()

    with st.sidebar:
        st.caption("Состояние сервиса")
        try:
            health = _cached_health(api.base_url)
            if health.get("status") == "ok":
                st.success("API онлайн")
            else:
                st.warning("API работает с ограничениями")
        except APIError:
            st.error("API недоступен")
            st.caption("Запустите `uvicorn api.main:app` и проверьте SMARTRECEIPT_API_URL.")

    return api


def format_percent(value, digits: int = 1, signed: bool = False) -> str:
    if value is None or value == "":
        return "—"
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return "—"
    pattern = f"{{:+.{digits}f}}" if signed else f"{{:.{digits}f}}"
    return pattern.format(number).replace(".", ",") + "%"


def format_money(value, symbol: bool = True, signed: bool = False) -> str:
    if value is None or value == "":
        return "—"
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return "—"
    formatted = f"{amount:,.2f}".replace(",", "\u00a0").replace(".", ",")
    if signed and amount > 0:
        formatted = "+" + formatted
    return f"{formatted} ₽" if symbol else formatted


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def format_date(value, fallback: str = "—") -> str:
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    parsed = parse_date(value)
    if parsed is None:
        return value or fallback
    return parsed.strftime("%d.%m.%Y")


SERVICE_LABELS = {
    "ok": "работает",
    "degraded": "работает с ограничениями",
    "paddleocr": "PaddleOCR",
    "keywords": "ключевые слова",
    "sentence-transformers": "эмбеддинги",
}


def service_label(value: str | None) -> str:
    return SERVICE_LABELS.get(value or "", value or "—")


STATUS_LABELS = {
    "ok": "Распознан",
    "partial": "Частично",
    "failed": "Не распознан",
}
STATUS_SHORT = {"ok": "ОК", "partial": "Частично", "failed": "Ошибка"}


def status_label(status: str, short: bool = False) -> str:
    mapping = STATUS_SHORT if short else STATUS_LABELS
    return mapping.get(status, status)


def status_badge(status: str) -> str:
    mapping = {
        "ok": ("sr-badge-ok", "Распознан"),
        "partial": ("sr-badge-warn", "Частично"),
        "failed": ("sr-badge-error", "Не распознан"),
    }
    css, label = mapping.get(status, ("sr-badge-info", status))
    return f'<span class="sr-badge {css}">{label}</span>'


def show_api_error(exc: Exception) -> None:
    if isinstance(exc, APIError):
        st.error(exc.message)
    else:
        st.error(f"Неожиданная ошибка: {exc}")
