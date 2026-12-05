"""Receipt endpoints: upload, CRUD and re-recognition."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile

from api.deps import get_app_settings, get_receipt_service
from api.schemas import (
    ReceiptCreate,
    ReceiptListOut,
    ReceiptOut,
    ReceiptUpdate,
    UploadResponse,
    draft_out,
    duplicate_out,
    receipt_out,
    receipt_summary_out,
)
from config import Settings
from database.repository import ReceiptFilters
from ml.ocr import (
    OCRError,
    OCRProcessingError,
    OCRUnavailableError,
    OCRValidationError,
)
from services.receipt_service import ReceiptNotFoundError, ReceiptService, ReceiptValidationError
from utils.money import to_kopecks

router = APIRouter(prefix="/receipts", tags=["Чеки"])

ALLOWED_CONTENT_TYPES = {
    "image/jpeg",
    "image/jpg",
    "image/png",
    "application/octet-stream",
}


def _error_message(exc: OCRError) -> str:
    return str(exc) or "Не удалось обработать изображение."


@router.post(
    "/upload",
    response_model=UploadResponse,
    summary="Распознать чек без сохранения",
    description=(
        "Загружает JPG/PNG, выполняет OCR и разбор, назначает категории и "
        "проверяет возможные дубликаты. Чек не сохраняется: пользователь "
        "может исправить данные и отправить их в POST /receipts."
    ),
)
async def upload_receipt(
    file: UploadFile = File(..., description="Фото чека в формате JPG или PNG"),
    store_hint: str | None = Form(default=None, max_length=200),
    settings: Settings = Depends(get_app_settings),
    service: ReceiptService = Depends(get_receipt_service),
) -> UploadResponse:
    if file.content_type and file.content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail="Поддерживаются только изображения JPG, JPEG и PNG.",
        )

    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"Файл слишком большой. Максимальный размер — {settings.max_upload_mb} МБ.",
        )

    try:
        result = service.process_upload(data, file.filename, store_hint=store_hint)
    except OCRUnavailableError as exc:
        raise HTTPException(status_code=503, detail=_error_message(exc)) from exc
    except OCRValidationError as exc:
        raise HTTPException(status_code=400, detail=_error_message(exc)) from exc
    except OCRProcessingError as exc:
        raise HTTPException(status_code=422, detail=_error_message(exc)) from exc
    except OCRError as exc:
        raise HTTPException(status_code=422, detail=_error_message(exc)) from exc

    return UploadResponse(
        draft=draft_out(result.parsed, result),
        duplicates=[duplicate_out(candidate) for candidate in result.duplicates],
    )


@router.get("", response_model=ReceiptListOut, summary="Список чеков с фильтрами")
def list_receipts(
    q: str | None = Query(default=None, max_length=200, description="Магазин или товар"),
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = Query(default=None, ge=0),
    max_amount: Decimal | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: ReceiptService = Depends(get_receipt_service),
) -> ReceiptListOut:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="Дата начала больше даты окончания.")
    try:
        min_kopecks = to_kopecks(min_amount) if min_amount is not None else None
        max_kopecks = to_kopecks(max_amount) if max_amount is not None else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if min_kopecks is not None and max_kopecks is not None and min_kopecks > max_kopecks:
        raise HTTPException(status_code=422, detail="Минимальная сумма больше максимальной.")

    receipts, total = service.list(
        ReceiptFilters(
            query=q,
            date_from=date_from,
            date_to=date_to,
            min_amount=min_kopecks,
            max_amount=max_kopecks,
            limit=limit,
            offset=offset,
        )
    )
    return ReceiptListOut(
        items=[receipt_summary_out(receipt) for receipt in receipts],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=ReceiptOut,
    status_code=201,
    summary="Сохранить чек",
    description=(
        "Сохраняет проверенный пользователем чек. Если передан image_hash уже "
        "существующего изображения и force=false, возвращается 409."
    ),
)
def create_receipt(
    payload: ReceiptCreate,
    force: bool = Query(default=False, description="Сохранить, несмотря на точный дубликат"),
    service: ReceiptService = Depends(get_receipt_service),
) -> ReceiptOut:
    if payload.image_hash and not force and service.check_exact_duplicate(payload.image_hash):
        raise HTTPException(
            status_code=409,
            detail=(
                "Чек с таким изображением уже сохранён. "
                "Проверьте историю или подтвердите сохранение (force=true)."
            ),
        )
    try:
        receipt = service.save(payload.model_dump())
    except ReceiptValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return receipt_out(receipt)


@router.get("/{receipt_id}", response_model=ReceiptOut, summary="Чек по идентификатору")
def get_receipt(receipt_id: int, service: ReceiptService = Depends(get_receipt_service)) -> ReceiptOut:
    try:
        return receipt_out(service.get(receipt_id))
    except ReceiptNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/{receipt_id}", response_model=ReceiptOut, summary="Изменить чек")
def update_receipt(
    receipt_id: int,
    payload: ReceiptUpdate,
    service: ReceiptService = Depends(get_receipt_service),
) -> ReceiptOut:
    try:
        receipt = service.update(receipt_id, payload.model_dump(exclude_unset=True))
    except ReceiptNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReceiptValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return receipt_out(receipt)


@router.delete("/{receipt_id}", status_code=204, summary="Удалить чек")
def delete_receipt(receipt_id: int, service: ReceiptService = Depends(get_receipt_service)) -> Response:
    try:
        service.delete(receipt_id)
    except ReceiptNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.post(
    "/{receipt_id}/reprocess",
    response_model=ReceiptOut,
    summary="Повторно распознать сохранённый чек",
)
def reprocess_receipt(
    receipt_id: int,
    service: ReceiptService = Depends(get_receipt_service),
) -> ReceiptOut:
    try:
        receipt = service.reprocess(receipt_id)
    except ReceiptNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OCRUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ReceiptValidationError, OCRProcessingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return receipt_out(receipt)
