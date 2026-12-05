"""FastAPI application entry point.

Run locally:
    uvicorn api.main:app --reload
Swagger UI:
    http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from api.routes import analytics, budget, prices, receipts
from api.schemas import HealthOut
from config import Settings, get_settings
from database.db import Database
from database.migrations import run_migrations
from ml.categorizer import Categorizer
from ml.ocr import OCRService

VERSION = "0.1.0"
logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    ocr_service: OCRService | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_directories()

    database = Database(settings.database_url)
    run_migrations(database.engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("SmartReceipt AI API started (db=%s)", settings.database_url)
        yield
        app.state.db.dispose()

    app = FastAPI(
        title=settings.app_name,
        version=VERSION,
        description=(
            "Распознавание кассовых чеков, категоризация товаров, аналитика "
            "расходов, бюджет и динамика цен. Денежные суммы в API — в рублях, "
            "внутри базы — в целых копейках."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.db = database
    app.state.ocr = ocr_service or OCRService(
        backend_name=settings.ocr_backend,
        lang=settings.ocr_lang,
        max_upload_mb=settings.max_upload_mb,
    )
    app.state.categorizer = Categorizer(
        backend=settings.categorizer_backend,
        threshold=settings.categorizer_threshold,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(receipts.router)
    app.include_router(analytics.router)
    app.include_router(budget.router)
    app.include_router(prices.router)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "detail": "Некорректные данные запроса.",
                "errors": jsonable_encoder(exc.errors()),
            },
        )

    @app.get("/", tags=["Служебные"], summary="Информация о сервисе")
    def root() -> dict:
        return {
            "name": settings.app_name,
            "version": VERSION,
            "docs": "/docs",
            "health": "/health",
        }

    @app.get("/health", response_model=HealthOut, tags=["Служебные"], summary="Проверка состояния")
    def health(request: Request) -> HealthOut:
        database_status = "ok"
        try:
            with request.app.state.db.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception as exc:  # noqa: BLE001 - health endpoint must not crash
            database_status = f"error: {exc}"
        return HealthOut(
            status="ok" if database_status == "ok" else "degraded",
            app=settings.app_name,
            version=VERSION,
            ocr_backend=request.app.state.ocr.backend_name,
            categorizer=request.app.state.categorizer.active_method,
            database=database_status,
        )

    return app


app = create_app()
