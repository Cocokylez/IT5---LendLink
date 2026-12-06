
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.services.loan_limits import (
    MAX_AMOUNT,
    MAX_RATE,
    MAX_TERM,
)


CENT = Decimal("0.01")
HUNDRED = Decimal("100")


def money(value):
    """Round a monetary value to two decimal places."""
    return Decimal(str(value)).quantize(
        CENT,
        rounding=ROUND_HALF_UP,
    )


def add_months(original_date: date, months: int) -> date:
    """Add calendar months, using the last valid day when necessary."""
    month_index = original_date.month - 1 + months
    year = original_date.year + month_index // 12
    month = month_index % 12 + 1

    day = min(original_date.day, monthrange(year, month)[1])

    return date(year, month, day)


def calculate_loan(
    principal,
    monthly_interest_rate,
    term_months: int,
):
    """
    Calculate a flat-rate loan.

    monthly_interest_rate is a percentage:
    Decimal("2") means 2% per month.
    """

    try:
        principal = Decimal(str(principal))
        rate = Decimal(str(monthly_interest_rate))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid loan amount or interest rate.")

    if not principal.is_finite() or principal <= 0:
        raise ValueError("Principal must be greater than zero.")

    if principal > MAX_AMOUNT:
        raise ValueError("Principal exceeds the maximum supported amount.")

    if principal != money(principal):
        raise ValueError("Principal cannot exceed two decimal places.")

    if not rate.is_finite() or rate < 0:
        raise ValueError("Interest rate cannot be negative or non-finite.")

    if rate > MAX_RATE:
        raise ValueError("Interest rate exceeds the maximum supported rate.")

    if rate != rate.quantize(Decimal("0.0001")):
        raise ValueError("Interest rate cannot exceed four decimal places.")

    if isinstance(term_months, bool) or not isinstance(term_months, int):
        raise ValueError("Loan term must be a whole number of months.")

    if term_months <= 0:
        raise ValueError("Loan term must be at least one month.")

    if term_months > MAX_TERM:
        raise ValueError(
            f"Loan term cannot exceed {MAX_TERM} months."
        )

    principal = money(principal)

    total_interest = money(
        principal * (rate / HUNDRED) * term_months
    )

    total_repayment = money(principal + total_interest)

    regular_installment = money(
        total_repayment / term_months
    )

    # Correct rounding differences in the final installment.
    final_installment = money(
        total_repayment
        - regular_installment * (term_months - 1)
    )

    if regular_installment <= 0 or final_installment <= 0:
        raise ValueError(
            "Loan terms produce zero or negative installment amounts."
        )

    if (
        regular_installment > MAX_AMOUNT
        or final_installment > MAX_AMOUNT
    ):
        raise ValueError(
            "Calculated installment exceeds the maximum supported amount."
        )

    return {
        "principal": principal,
        "monthly_interest_rate": rate,
        "term_months": term_months,
        "total_interest": total_interest,
        "total_repayment": total_repayment,
        "regular_installment": regular_installment,
        "final_installment": final_installment,
    }


def generate_schedule(
    principal,
    monthly_interest_rate,
    term_months: int,
    first_due_date: date,
):
    """Generate equal monthly installments and their due dates."""

    if (
        not isinstance(first_due_date, date)
        or isinstance(first_due_date, datetime)
    ):
        raise ValueError(
            "First due date must be a date, not a datetime."
        )

    loan = calculate_loan(
        principal,
        monthly_interest_rate,
        term_months,
    )

    # Ensure the complete schedule fits within the calendar range.
    try:
        add_months(
            first_due_date,
            loan["term_months"] - 1,
        )
    except (ValueError, OverflowError):
        raise ValueError(
            "Repayment schedule exceeds the supported date range."
        )

    schedule = []

    for number in range(1, loan["term_months"] + 1):
        amount = (
            loan["final_installment"]
            if number == loan["term_months"]
            else loan["regular_installment"]
        )

        schedule.append({
            "installment_number": number,
            "due_date": add_months(
                first_due_date,
                number - 1,
            ),
            "amount_due": amount,
        })

    return schedule