from datetime import date
from decimal import Decimal

from app.services.datetime_utils import ph_today


def determine_installment_status(
    amount_due,
    amount_paid,
    due_date: date,
    as_of: date | None = None,
) -> str:
    """Determine an installment's status from its balance and due date."""

    if as_of is None:
        as_of = ph_today()

    outstanding = (
        Decimal(str(amount_due))
        - Decimal(str(amount_paid))
    )

    if outstanding <= 0:
        return "paid"

    if due_date < as_of:
        return "overdue"

    if due_date == as_of:
        return "pending"

    return "upcoming"