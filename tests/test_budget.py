from __future__ import annotations

from datetime import date

import pytest

from services.budget_service import BudgetService


def _seed(session, add_receipt) -> None:
    add_receipt(purchase_date=date(2024, 3, 1), total=8000)
    add_receipt(purchase_date=date(2024, 3, 15), total=10000)
    add_receipt(purchase_date=date(2024, 2, 10), total=5000)


def test_budget_not_set(session, add_receipt) -> None:
    _seed(session, add_receipt)
    data = BudgetService(session).get(2024, 3)
    assert data["status"] == "not_set"
    assert data["spent"] == 18000
    assert data["limit_amount"] is None
    assert data["remaining"] is None
    assert data["receipts_count"] == 2


def test_budget_warning_at_80_percent(session, add_receipt) -> None:
    _seed(session, add_receipt)
    service = BudgetService(session)
    # The service accepts rubles; the database stores kopecks.
    service.set_limit(2024, 3, 200)

    data = service.get(2024, 3)
    assert data["limit_amount"] == 20000
    assert data["spent"] == 18000
    assert data["remaining"] == 2000
    assert data["percent_used"] == 90
    assert data["status"] == "warning"


def test_budget_ok_and_exceeded(session, add_receipt) -> None:
    _seed(session, add_receipt)
    service = BudgetService(session)

    service.set_limit(2024, 3, 300)
    assert service.get(2024, 3)["status"] == "ok"

    service.set_limit(2024, 3, 150)
    exceeded = service.get(2024, 3)
    assert exceeded["status"] == "exceeded"
    assert exceeded["remaining"] == -3000


def test_budget_persists_between_sessions(db, session, add_receipt) -> None:
    _seed(session, add_receipt)
    BudgetService(session).set_limit(2024, 3, 250)
    session.commit()

    with db.session() as other_session:
        data = BudgetService(other_session).get(2024, 3)
        assert data["limit_amount"] == 25000
        assert data["spent"] == 18000


def test_invalid_month_rejected(session) -> None:
    with pytest.raises(ValueError, match="Месяц"):
        BudgetService(session).get(2024, 13)
