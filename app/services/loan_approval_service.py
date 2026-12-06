
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.extensions import db
from app.models import Loan, Installment
from app.services.loan_calculator import generate_schedule
from app.services.authorization_service import require_lender_access
from app.services.loan_limits import MAX_TERM


def approve_loan(
    loan_id: int,
    actor_user_id: int,
    approved_principal,
    monthly_interest_rate,
    term_months: int,
    first_due_date: date,
) -> Loan:
    try:
        loan = db.session.execute(
            select(Loan)
            .where(Loan.id == loan_id)
            .with_for_update()
        ).scalar_one_or_none()

        if loan is None:
            raise ValueError("Loan not found.")

        # Only the lender's owner may approve this loan.
        require_lender_access(actor_user_id, loan.lender_id)

        if loan.status != "pending":
            raise ValueError("Only pending loans can be approved.")

        principal = Decimal(str(approved_principal))
        rate = Decimal(str(monthly_interest_rate))

        if not principal.is_finite() or principal <= 0:
            raise ValueError("Principal must be a positive amount.")

        if not rate.is_finite() or rate < 0:
            raise ValueError(
                "Monthly interest rate cannot be negative."
            )

        if isinstance(term_months, bool) or not isinstance(
            term_months, int
        ):
            raise ValueError(
                "Loan term must be a whole number of months."
            )

        if term_months <= 0:
            raise ValueError("Loan term must be at least one month.")

        if term_months > MAX_TERM:
            raise ValueError(
                f"Loan term cannot exceed {MAX_TERM} months."
            )

        if (
            not isinstance(first_due_date, date)
            or isinstance(first_due_date, datetime)
        ):
            raise ValueError(
                "First due date must be a date, not a datetime."
            )

        if loan.installments:
            raise ValueError("A repayment schedule already exists.")

        schedule = generate_schedule(
            principal=principal,
            monthly_interest_rate=rate,
            term_months=term_months,
            first_due_date=first_due_date,
        )

        loan.principal = principal.quantize(Decimal("0.01"))
        loan.monthly_interest_rate = rate
        loan.term_months = term_months
        loan.status = "approved"
        loan.approved_at = datetime.now(timezone.utc)

        for item in schedule:
            db.session.add(
                Installment(
                    loan_id=loan.id,
                    installment_number=item["installment_number"],
                    due_date=item["due_date"],
                    amount_due=item["amount_due"],
                    amount_paid=Decimal("0.00"),
                    status="upcoming",
                )
            )

        db.session.commit()
        return loan

    except Exception:
        db.session.rollback()
        raise
