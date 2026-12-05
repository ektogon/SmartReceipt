"""Monthly budget endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_budget_service
from api.schemas import BudgetOut, BudgetSetIn, budget_out
from services.budget_service import BudgetService

router = APIRouter(prefix="/budget", tags=["Бюджет"])


@router.get("", response_model=BudgetOut, summary="Бюджет на месяц")
def get_budget(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    today = date.today()
    try:
        data = service.get(year or today.year, month or today.month)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return budget_out(data)


@router.post("", response_model=BudgetOut, summary="Установить бюджет на месяц")
def set_budget(
    payload: BudgetSetIn,
    service: BudgetService = Depends(get_budget_service),
) -> BudgetOut:
    try:
        data = service.set_limit(payload.year, payload.month, payload.limit_amount)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return budget_out(data)
