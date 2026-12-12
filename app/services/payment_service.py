import sqlite3
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256

from pymysql.err import IntegrityError as MySQLIntegrityError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Loan, Installment, Payment, PaymentAllocation
from app.services.authorization_service import require_lender_access
from app.services.datetime_utils import ph_today, utc_now
from app.services.installment_status import determine_installment_status
from app.services.loan_limits import MAX_AMOUNT


CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(CENT)


class DuplicatePaymentError(ValueError):
    """Raised when the same payment form is submitted more than once."""


class InactiveLoanPaymentError(ValueError):
    """Raised when a new payment is submitted for an inactive loan."""


def payment_submission_key(loan_id: int, submission_token) -> str:
    """Turn a form's one-time token into the key saved with the payment."""

    if (
        not isinstance(submission_token, str)
        or not submission_token.strip()
        or len(submission_token) > 128
    ):
        raise ValueError("Invalid payment submission identifier.")

    return sha256(
        f"{loan_id}:{submission_token}".encode("utf-8")
    ).hexdigest()


def payment_already_recorded(submission_key: str, *, current=False) -> bool:
    """Return whether a payment with this submission key is saved."""

    query = select(Payment.id).where(Payment.submission_key == submission_key)
    if current:
        query = query.with_for_update()
    return db.session.scalar(query) is not None


def _raise_if_duplicate_after_loan_change(submission_key):
    # Unlike a snapshot read, this sees a payment committed while we waited
    # for the loan lock. Use it only when rejecting payment so a missing key
    # cannot hold an index gap lock while we attempt an insert.
    if submission_key is not None and payment_already_recorded(
        submission_key, current=True
    ):
        raise DuplicatePaymentError("This payment has already been recorded.")


def _is_duplicate_payment_error(error: IntegrityError) -> bool:
    """Identify violations of the payment submission key."""

    original_error = error.orig

    # MySQL duplicate unique constraint.
    if isinstance(original_error, MySQLIntegrityError):
        if len(original_error.args) < 2:
            return False

        error_code = original_error.args[0]
        error_message = str(original_error.args[1])

        return error_code == 1062 and error_message.endswith(
            (
                "for key 'payments.uq_payments_submission_key'",
                "for key 'uq_payments_submission_key'",
            )
        )

    # SQLite unique constraint used by automated tests.
    if isinstance(original_error, sqlite3.IntegrityError):
        return (
            getattr(original_error, "sqlite_errorcode", None)
            == sqlite3.SQLITE_CONSTRAINT_UNIQUE
            and str(original_error)
            == "UNIQUE constraint failed: payments.submission_key"
        )

    return False


def record_payment(
    loan_id: int,
    amount,
    payment_date: date,
    recorded_by_user_id: int,
    reference_number: str | None = None,
    notes: str | None = None,
    submission_token: str | None = None,
) -> Payment:
    """Record a payment and allocate it to the oldest unpaid installments.

    With a submission_token (one per payment form), sending the same form
    again raises DuplicatePaymentError instead of recording it twice.
    """

    submission_key = None

    try:
        loan = db.session.execute(
            select(Loan)
            .where(Loan.id == loan_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        if loan is None:
            raise ValueError("Loan not found.")

        if recorded_by_user_id is None:
            raise ValueError("The recording user is required.")

        require_lender_access(recorded_by_user_id, loan.lender_id)

        # Stop a double-click or retry of the same payment form. If two copies
        # arrive at the same moment, the unique key in the database stops the
        # second one when it is saved (see the IntegrityError handler below).
        if submission_token is not None:
            submission_key = payment_submission_key(loan.id, submission_token)

            if payment_already_recorded(submission_key):
                raise DuplicatePaymentError(
                    "This payment has already been recorded."
                )

        if loan.status != "active":
            _raise_if_duplicate_after_loan_change(submission_key)
            raise InactiveLoanPaymentError(
                "Payments can only be recorded for active loans."
            )

        # Validate payment amount before rounding.
        try:
            payment_amount = Decimal(str(amount))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError("Payment amount must be a valid number.")

        if not payment_amount.is_finite() or payment_amount <= 0:
            raise ValueError("Payment amount must be positive.")

        if payment_amount > MAX_AMOUNT:
            raise ValueError(
                "Payment amount exceeds the maximum supported amount."
            )

        if payment_amount != money(payment_amount):
            raise ValueError(
                "Payment amount cannot exceed two decimal places."
            )

        payment_amount = money(payment_amount)

        # Validate payment date using Philippine time.
        if (
            not isinstance(payment_date, date)
            or isinstance(payment_date, datetime)
        ):
            raise ValueError("A valid payment date is required.")

        today = ph_today()

        if payment_date > today:
            raise ValueError(
                "Payment date cannot be in the future."
            )

        installments = db.session.execute(
            select(Installment)
            .where(Installment.loan_id == loan.id)
            .order_by(
                Installment.due_date,
                Installment.installment_number,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars().all()

        if not installments:
            raise ValueError(
                "No repayment schedule exists for this loan."
            )

        outstanding = sum(
            (
                money(item.amount_due) - money(item.amount_paid)
                for item in installments
            ),
            Decimal("0.00"),
        )

        if payment_amount > outstanding:
            _raise_if_duplicate_after_loan_change(submission_key)
            raise ValueError(
                f"Payment exceeds the outstanding balance of {outstanding}."
            )

        if reference_number is not None:
            reference_number = reference_number.strip() or None

        payment = Payment(
            loan_id=loan.id,
            amount=payment_amount,
            payment_date=payment_date,
            reference_number=reference_number,
            notes=notes,
            recorded_by_user_id=recorded_by_user_id,
            submission_key=submission_key,
        )

        db.session.add(payment)
        db.session.flush()

        remaining = payment_amount

        # Allocate payment to the oldest unpaid installments.
        for installment in installments:
            balance = money(
                money(installment.amount_due)
                - money(installment.amount_paid)
            )

            if balance <= 0:
                continue

            if remaining <= 0:
                break

            allocated = min(remaining, balance)

            db.session.add(
                PaymentAllocation(
                    payment_id=payment.id,
                    installment_id=installment.id,
                    loan_id=loan.id,
                    amount=allocated,
                )
            )

            installment.amount_paid = money(
                money(installment.amount_paid) + allocated
            )

            remaining = money(remaining - allocated)

        if remaining != Decimal("0.00"):
            raise ValueError(
                "Payment could not be fully allocated. Transaction cancelled."
            )

        # Apply consistent statuses to the entire repayment schedule.
        for installment in installments:
            installment.status = determine_installment_status(
                amount_due=installment.amount_due,
                amount_paid=installment.amount_paid,
                due_date=installment.due_date,
                as_of=today,
            )

        # Complete the loan when every installment is fully paid.
        if all(
            money(item.amount_paid) >= money(item.amount_due)
            for item in installments
        ):
            loan.status = "completed"
            loan.completed_at = utc_now()

        db.session.commit()

        return payment

    except IntegrityError as exc:
        db.session.rollback()

        # Only a repeated submission key means the payment was already saved.
        if (
            submission_key is not None
            and _is_duplicate_payment_error(exc)
        ):
            raise DuplicatePaymentError(
                "This payment has already been recorded."
            ) from exc

        # Keep other database errors as they are.
        raise

    except Exception:
        db.session.rollback()
        raise
