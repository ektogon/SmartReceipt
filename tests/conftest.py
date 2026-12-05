from __future__ import annotations

import sys
from datetime import date, time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Settings  # noqa: E402
from database.db import Database  # noqa: E402
from database.migrations import run_migrations  # noqa: E402
from database.models import Receipt, ReceiptItem  # noqa: E402
from ml.categorizer import Categorizer  # noqa: E402
from ml.ocr import OCRService  # noqa: E402
from services.receipt_service import ReceiptService  # noqa: E402
from tests.fakes import StubOCRBackend  # noqa: E402
from utils.text import normalize_product_name  # noqa: E402


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        data_dir=tmp_path / "data",
        ocr_backend="auto",
        categorizer_backend="keyword",
        max_upload_mb=5,
    )


@pytest.fixture
def db(test_settings: Settings) -> Database:
    test_settings.ensure_directories()
    database = Database(test_settings.database_url)
    run_migrations(database.engine)
    yield database
    database.dispose()


@pytest.fixture
def session(db: Database):
    with db.session() as active_session:
        yield active_session


@pytest.fixture
def receipt_service(session, test_settings: Settings) -> ReceiptService:
    return ReceiptService(
        session=session,
        settings=test_settings,
        ocr=OCRService(backend=StubOCRBackend()),
        categorizer=Categorizer(backend="keyword"),
    )


@pytest.fixture
def add_receipt(session):
    def _add(
        *,
        store: str | None = "Магнит",
        purchase_date: date | None = date(2024, 3, 15),
        purchase_time: time | None = time(12, 0),
        total: int | None = 10000,
        items: list[tuple[str, str, int | None, int | None]] | None = None,
        image_hash: str | None = None,
        image_path: str | None = None,
        created_at=None,
    ) -> Receipt:
        receipt = Receipt(
            store_name=store,
            purchase_date=purchase_date,
            purchase_time=purchase_time,
            total_amount=total,
            currency="RUB",
            image_hash=image_hash,
            image_path=image_path,
            original_filename="receipt.png",
            raw_ocr_text="test",
            ocr_confidence=0.9,
            parse_status="ok",
        )
        if created_at is not None:
            receipt.created_at = created_at
        for position, (name, quantity, unit_price, total_price) in enumerate(items or []):
            receipt.items.append(
                ReceiptItem(
                    product_name=name,
                    normalized_name=normalize_product_name(name),
                    quantity=quantity,
                    unit_price=unit_price,
                    total_price=total_price,
                    category="Прочее",
                    category_confidence=0.5,
                    position=position,
                )
            )
        session.add(receipt)
        session.flush()
        return receipt

    return _add


@pytest.fixture
def app(test_settings: Settings):
    from api.main import create_app

    application = create_app(
        test_settings,
        ocr_service=OCRService(backend=StubOCRBackend()),
    )
    with TestClient(application) as client:
        yield application, client
