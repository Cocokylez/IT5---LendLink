from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select, func

from app.extensions import db
from app.models import Loan, Installment, BorrowerProfile


PH_TIME = timezone(timedelta(hours=8))


def get_borrower_loan_warnings(
    borrower_profile_id: int,
    as_of: date | None = None,
) -> dict:
    """Retrieve a borrower's active loan and overdue warnings."""

    if as_of is None:
        as_of = datetime.now(PH_TIME).date()

    borrower = db.session.get(
        BorrowerProfile,
        borrower_profile_id,
    )

    if borrower is None:
        raise ValueError("Borrower profile not found.")

    active_loan_count = db.session.execute(
        select(func.count(Loan.id))
        .where(
            Loan.borrower_profile_id == borrower_profile_id,
            Loan.status == "active",
        )
    ).scalar_one()

    overdue_installment_count = db.session.execute(
        select(func.count(Installment.id))
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.borrower_profile_id == borrower_profile_id,
            Loan.status == "active",
            Installment.due_date < as_of,
            Installment.amount_paid < Installment.amount_due,
        )
    ).scalar_one()

    warnings = []

    if active_loan_count == 1:
        warnings.append(
            "Borrower has an existing active loan."
        )

    elif active_loan_count > 1:
        warnings.append(
            "Borrower has multiple active loans."
        )

    if overdue_installment_count > 0:
        warnings.append(
            "Borrower has overdue loan installments."
        )

    return {
        "active_loan_count": active_loan_count,
        "overdue_installment_count": overdue_installment_count,
        "has_active_loans": active_loan_count > 0,
        "has_multiple_active_loans": active_loan_count > 1,
        "has_overdue_installments": overdue_installment_count > 0,
        "warnings": warnings,
    }