
from datetime import date
from decimal import Decimal

import pytest

from app.services.installment_status import (
    determine_installment_status,
)


@pytest.mark.parametrize(
    "amount_paid, due_date, expected_status",
    [
        ("1000.00", date(2026, 12, 6), "paid"),
        ("1000.00", date(2026, 12, 7), "paid"),
        ("1000.00", date(2026, 12, 8), "paid"),
        ("400.00", date(2026, 12, 6), "overdue"),
        ("400.00", date(2026, 12, 7), "pending"),
        ("400.00", date(2026, 12, 8), "upcoming"),
        ("0.00", date(2026, 12, 6), "overdue"),
        ("0.00", date(2026, 12, 7), "pending"),
        ("0.00", date(2026, 12, 8), "upcoming"),
    ],
)
def test_installment_status_rules(
    amount_paid,
    due_date,
    expected_status,
):
    result = determine_installment_status(
        amount_due=Decimal("1000.00"),
        amount_paid=Decimal(amount_paid),
        due_date=due_date,
        as_of=date(2026, 12, 7),
    )

    assert result == expected_status


def test_default_status_date_uses_philippine_date(monkeypatch):
    monkeypatch.setattr(
        "app.services.installment_status.ph_today",
        lambda: date(2026, 12, 7),
    )

    result = determine_installment_status(
        amount_due=Decimal("1000.00"),
        amount_paid=Decimal("400.00"),
        due_date=date(2026, 12, 7),
    )

    assert result == "pending"
