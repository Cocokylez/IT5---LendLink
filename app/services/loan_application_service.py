from decimal import Decimal

from sqlalchemy import select

from app.extensions import db
from app.models import User, BorrowerProfile, Loan
from app.services.loan_offering_service import (
    validate_loan_application,
)


def submit_loan_application(
    actor_user_id: int,
    offering_id: int,
    requested_amount,
    term_months: int,
) -> Loan:
    """Submit a loan application for an authenticated borrower."""

    try:
        user = db.session.get(User, actor_user_id)

        if (
            user is None
            or not user.is_active
            or not user.has_role(User.ROLE_BORROWER)
        ):
            raise PermissionError(
                "Only active borrower accounts can submit "
                "loan applications."
            )

        borrower = db.session.execute(
            select(BorrowerProfile).where(
                BorrowerProfile.user_id == user.id
            )
        ).scalar_one_or_none()

        if borrower is None:
            raise ValueError("Borrower profile not found.")

        # Validate offering availability and requested terms.
        offering = validate_loan_application(
            offering_id=offering_id,
            requested_amount=requested_amount,
            term_months=term_months,
        )

        # Copy the offering terms into the application.
        loan = Loan(
            borrower_profile_id=borrower.id,
            lender_id=offering.lender_id,
            loan_offering_id=offering.id,
            principal=Decimal(str(requested_amount)).quantize(
                Decimal("0.01")
            ),
            monthly_interest_rate=offering.monthly_interest_rate,
            term_months=term_months,
            status="pending",
        )

        db.session.add(loan)
        db.session.commit()

        return loan

    except Exception:
        db.session.rollback()
        raise