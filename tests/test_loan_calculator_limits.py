from datetime import date, datetime
from decimal import Decimal

import pytest

from app.services.loan_calculator import (
    calculate_loan,
    generate_schedule,
)
from app.services.loan_limits import (
    MAX_AMOUNT,
    MAX_RATE,
    MAX_TERM,
)


@pytest.mark.parametrize(
    "principal,rate,term",
    [
        ("NaN", "2", 6),
        ("Infinity", "2", 6),
        ("10000", "NaN", 6),
        ("10000", "Infinity", 6),
        ("invalid", "2", 6),
        ("10000", "invalid", 6),
        ("10000.001", "2", 6),
        ("10000", "2.00001", 6),
        ("10000", "2", 6.5),
        ("10000", "2", True),
        ("10000", "2", "6"),
        ("10000", "2", MAX_TERM + 1),
        (MAX_AMOUNT + Decimal("0.01"), "2", 6),
        ("10000", MAX_RATE + Decimal("0.0001"), 6),
    ],
)
def test_invalid_financial_limits(principal, rate, term):
    with pytest.raises(ValueError):
        calculate_loan(principal, rate, term)


@pytest.mark.parametrize(
    "principal,rate,term",
    [
        ("0.01", "0", 120),
        ("1.00", "0", 120),
    ],
)
def test_nonpositive_installments_are_rejected(
    principal, rate, term
):
    with pytest.raises(
        ValueError,
        match="zero or negative installment",
    ):
        calculate_loan(principal, rate, term)


def test_installment_overflow_is_rejected():
    with pytest.raises(
        ValueError,
        match="Calculated installment exceeds",
    ):
        calculate_loan(
            MAX_AMOUNT,
            "2",
            1,
        )


def test_maximum_supported_principal():
    result = calculate_loan(
        MAX_AMOUNT,
        "0",
        1,
    )

    assert result["total_repayment"] == MAX_AMOUNT
    assert result["regular_installment"] == MAX_AMOUNT
    assert result["final_installment"] == MAX_AMOUNT


def test_maximum_supported_interest_rate():
    result = calculate_loan(
        "1000.00",
        MAX_RATE,
        1,
    )

    assert result["monthly_interest_rate"] == MAX_RATE
    assert result["final_installment"] > 0


def test_maximum_supported_repayment_term():
    schedule = generate_schedule(
        "120000.00",
        "0",
        MAX_TERM,
        date(2027, 1, 31),
    )

    assert len(schedule) == MAX_TERM

    assert all(
        item["amount_due"] == Decimal("1000.00")
        for item in schedule
    )

    assert sum(
        item["amount_due"] for item in schedule
    ) == Decimal("120000.00")


@pytest.mark.parametrize(
    "first_due_date",
    [
        None,
        "2027-01-31",
        datetime(2027, 1, 31, 12, 0),
    ],
)
def test_invalid_schedule_date_type(first_due_date):
    with pytest.raises(ValueError):
        generate_schedule(
            "10000.00",
            "2",
            6,
            first_due_date,
        )


def test_schedule_date_overflow():
    with pytest.raises(
        ValueError,
        match="exceeds the supported date range",
    ):
        generate_schedule(
            "10000.00",
            "2",
            6,
            date(9999, 12, 31),
        )
