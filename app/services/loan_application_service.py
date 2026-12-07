import sqlite3
from decimal import Decimal
from hashlib import sha256

from pymysql.err import IntegrityError as MySQLIntegrityError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import User, BorrowerProfile, Loan
from app.services.loan_offering_service import (
    validate_loan_application,
)


class DuplicateLoanApplicationError(ValueError):
    """Raised when a confirmation has already been submitted."""


def _is_duplicate_submission_error(
    error: IntegrityError,
) -> bool:
    """Identify violations of the application submission key."""

    original_error = error.orig

    # MySQL duplicate unique constraint.
    if isinstance(original_error, MySQLIntegrityError):
        if len(original_error.args) < 2:
            return False

        error_code = original_error.args[0]
        error_message = str(original_error.args[1])

        return error_code == 1062 and error_message.endswith(
            (
                "for key 'loans.uq_loans_application_submission_key'",
                "for key 'uq_loans_application_submission_key'",
            )
        )

    # SQLite unique constraint used by automated tests.
    if isinstance(original_error, sqlite3.IntegrityError):
        return (
            getattr(original_error, "sqlite_errorcode", None)
            == sqlite3.SQLITE_CONSTRAINT_UNIQUE
            and str(original_error)
            == "UNIQUE constraint failed: loans.application_submission_key"
        )

    return False


def submit_loan_application(
    actor_user_id: int,
    offering_id: int,
    requested_amount,
    term_months: int,
    submission_nonce: str | None = None,
) -> Loan:
    """Submit a loan application for an authenticated borrower."""

    submission_key = None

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

        # Generate a persistent application submission key.
        if submission_nonce is not None:
            if (
                not isinstance(submission_nonce, str)
                or not submission_nonce.strip()
                or len(submission_nonce) > 128
            ):
                raise ValueError(
                    "Invalid application submission identifier."
                )

            submission_key = sha256(
                f"{borrower.id}:{submission_nonce}".encode("utf-8")
            ).hexdigest()

            existing_loan_id = db.session.scalar(
                select(Loan.id).where(
                    Loan.application_submission_key == submission_key
                )
            )

            if existing_loan_id is not None:
                raise DuplicateLoanApplicationError(
                    "This loan application has already been submitted."
                )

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
            application_submission_key=submission_key,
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

    except IntegrityError as exc:
        db.session.rollback()

        # Only submission-key collisions are duplicate applications.
        if (
            submission_key is not None
            and _is_duplicate_submission_error(exc)
        ):
            raise DuplicateLoanApplicationError(
                "This loan application has already been submitted."
            ) from exc

        # Preserve unrelated database integrity errors.
        raise

    except Exception:
        db.session.rollback()
        raise
