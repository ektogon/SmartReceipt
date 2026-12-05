"""Price history endpoints."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from api.deps import get_price_service
from api.schemas import PriceHistoryOut, ProductOut, price_history_out, product_out
from services.price_service import PriceService
from utils.text import normalize_product_name

router = APIRouter(prefix="/prices", tags=["Динамика цен"])


@router.get("/products", response_model=list[ProductOut], summary="Товары с историей цен")
def products(
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
    service: PriceService = Depends(get_price_service),
) -> list[ProductOut]:
    return [product_out(row) for row in service.list_products(query=q, limit=limit)]


@router.get("/history", response_model=PriceHistoryOut, summary="История цен товара")
def history(
    normalized_name: str | None = Query(default=None, max_length=300),
    product: str | None = Query(default=None, max_length=300),
    date_from: date | None = None,
    date_to: date | None = None,
    service: PriceService = Depends(get_price_service),
) -> PriceHistoryOut:
    key = normalized_name or (normalize_product_name(product) if product else "")
    if not key:
        raise HTTPException(
            status_code=422,
            detail="Укажите normalized_name или product для поиска истории цен.",
        )
    data = service.history(key, date_from=date_from, date_to=date_to)
    if data["observations"] == 0:
        raise HTTPException(status_code=404, detail="История цен для этого товара не найдена.")
    return price_history_out(data)
