"""Seed a separate demo database with synthetic receipts.

The script never touches the main ``data/smartreceipt.db`` unless you point
``--database-url`` at it. It refuses to add data to a non-empty database
unless ``--force`` is passed.

Usage:
    .venv\\Scripts\\python.exe scripts\\seed_demo_data.py
    DATABASE_URL=sqlite:///./data/demo.db .venv/bin/python scripts/seed_demo_data.py

Then start the API against the demo database:
    $env:DATABASE_URL='sqlite:///./data/demo.db'
    .venv\\Scripts\\python.exe -m uvicorn api.main:app --port 8000
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import func, select  # noqa: E402

from config import Settings  # noqa: E402
from database.db import Database  # noqa: E402
from database.migrations import run_migrations  # noqa: E402
from database.models import Receipt  # noqa: E402
from ml.categorizer import Categorizer  # noqa: E402
from ml.ocr import OCRService  # noqa: E402
from services.budget_service import BudgetService  # noqa: E402
from services.receipt_service import ReceiptService  # noqa: E402

# (offset_days, store, [(name, quantity, unit_price_rub, total_rub, category)])
DEMO_RECEIPTS: list[tuple[int, str, list[tuple[str, str, str, str, str]]]] = [
    (
        0,
        "Пятёрочка",
        [
            ("Молоко 3,2% 1Л", "2", "89.90", "179.80", "Продукты"),
            ("Хлеб Бородинский", "1", "59.90", "59.90", "Продукты"),
            ("Сыр Российский 200Г", "1", "249.00", "249.00", "Продукты"),
            ("Средство для посуды", "1", "149.50", "149.50", "Бытовая химия"),
        ],
    ),
    (
        2,
        "Магнит",
        [
            ("Молоко 3,2% 1Л", "1", "95.90", "95.90", "Продукты"),
            ("Яйца С1 10 шт", "1", "129.90", "129.90", "Продукты"),
            ("Куриное филе 1 кг", "1", "319.00", "319.00", "Продукты"),
        ],
    ),
    (
        6,
        "Лента",
        [
            ("Молоко 3,2% 1Л", "1", "99.90", "99.90", "Продукты"),
            ("Сыр Российский 200Г", "1", "259.00", "259.00", "Продукты"),
            ("Овощи для салата", "1", "187.40", "187.40", "Продукты"),
            ("Кофе молотый 250Г", "1", "449.00", "449.00", "Продукты"),
        ],
    ),
    (
        11,
        "Аптека Здоровье",
        [
            ("Витамин D3", "1", "350.00", "350.00", "Аптека"),
            ("Парацетамол", "1", "89.50", "89.50", "Аптека"),
        ],
    ),
    (
        18,
        "АЗС Лукойл",
        [("Бензин АИ-95", "1", "2500.00", "2500.00", "Транспорт")],
    ),
    (
        33,
        "Пятёрочка",
        [
            ("Молоко 3,2% 1Л", "1", "92.90", "92.90", "Продукты"),
            ("Хлеб Бородинский", "1", "55.90", "55.90", "Продукты"),
            ("Йогурт натуральный", "1", "79.90", "79.90", "Продукты"),
        ],
    ),
    (
        40,
        "DNS",
        [("Наушники Bluetooth", "1", "2990.00", "2990.00", "Электроника")],
    ),
    (
        47,
        "Магнит",
        [
            ("Молоко 3,2% 1Л", "1", "94.90", "94.90", "Продукты"),
            ("Сыр Российский 200Г", "1", "239.00", "239.00", "Продукты"),
        ],
    ),
    (
        62,
        "Кафе Кофе Хауз",
        [
            ("Капучино", "1", "220.00", "220.00", "Развлечения"),
            ("Круассан", "1", "180.00", "180.00", "Развлечения"),
        ],
    ),
]


def _total(items: list[tuple[str, str, str, str, str]]) -> Decimal:
    return sum((Decimal(item[3]) for item in items), Decimal("0"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL", "sqlite:///./data/demo.db"),
        help="SQLAlchemy URL (default: sqlite:///./data/demo.db)",
    )
    parser.add_argument(
        "--data-dir",
        default=os.getenv("DATA_DIR", "./data"),
        help="Directory for uploads (default: ./data)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Append demo data even if the database already contains receipts",
    )
    args = parser.parse_args()

    settings = Settings(
        database_url=args.database_url,
        data_dir=Path(args.data_dir),
        ocr_backend="mock",
        categorizer_backend="keyword",
    )
    settings.ensure_directories()

    database = Database(settings.database_url)
    run_migrations(database.engine)

    with database.session() as session:
        existing = int(session.execute(select(func.count(Receipt.id))).scalar() or 0)
        if existing and not args.force:
            print(
                f"В базе уже есть {existing} чек(ов). Демо-данные не добавлены. "
                "Используйте --force, чтобы добавить их всё равно."
            )
            return 1

        service = ReceiptService(
            session=session,
            settings=settings,
            ocr=OCRService(backend_name="mock"),
            categorizer=Categorizer(backend="keyword"),
        )
        today = date.today()
        for offset, store, items in DEMO_RECEIPTS:
            purchase_date = today - timedelta(days=offset)
            service.save(
                {
                    "store_name": store,
                    "purchase_date": purchase_date,
                    "purchase_time": time(12, 30) if offset % 2 == 0 else None,
                    "total_amount": f"{_total(items):.2f}",
                    "currency": "RUB",
                    "parse_status": "ok",
                    "items": [
                        {
                            "product_name": name,
                            "quantity": quantity,
                            "unit_price": unit_price,
                            "total_price": total_price,
                            "category": category,
                            "category_confidence": 0.95,
                        }
                        for name, quantity, unit_price, total_price, category in items
                    ],
                }
            )

        budget_service = BudgetService(session)
        current = budget_service.get(today.year, today.month)
        # Leave a small buffer so the demo shows the 80% warning state.
        spent_rub = Decimal(current["spent"]) / 100
        limit = max(Decimal("1000"), spent_rub + Decimal("150"))
        budget_service.set_limit(today.year, today.month, limit)

        print(f"Добавлено чеков: {len(DEMO_RECEIPTS)}")
        print(f"База: {settings.database_url}")
        print(
            f"Бюджет {today.year}-{today.month:02d}: лимит {limit:.2f} ₽, "
            f"потрачено {Decimal(current['spent']) / 100:.2f} ₽"
        )
        print("Запустите API с этим DATABASE_URL и откройте Streamlit.")

    database.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
