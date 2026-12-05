"""FastAPI dependency providers."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from config import Settings
from services.analytics_service import AnalyticsService
from services.budget_service import BudgetService
from services.price_service import PriceService
from services.receipt_service import ReceiptService


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.db.session() as session:
        yield session


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_receipt_service(
    request: Request,
    session: Session = Depends(get_session),
) -> ReceiptService:
    return ReceiptService(
        session=session,
        settings=request.app.state.settings,
        ocr=request.app.state.ocr,
        categorizer=request.app.state.categorizer,
    )


def get_analytics_service(session: Session = Depends(get_session)) -> AnalyticsService:
    return AnalyticsService(session)


def get_budget_service(session: Session = Depends(get_session)) -> BudgetService:
    return BudgetService(session)


def get_price_service(session: Session = Depends(get_session)) -> PriceService:
    return PriceService(session)
