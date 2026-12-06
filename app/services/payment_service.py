
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.extensions import db
from app.models import Loan, Installment, Payment, PaymentAllocation
from app.services.authorization_service import require_lender_access
from app.services.datetime_utils import ph_today, utc_now
from app.services.installment_status import determine_installment_status
from app.services.loan_limits import MAX_AMOUNT


CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(CENT)


def record_payment(
    loan_id: int,
    amount,
    payment_date: date,
    recorded_by_user_id: int,
    reference_number: str | None = None,
    notes: str | None = None,
) -> Payment:
    """Record a payment and allocate it to the oldest unpaid installments."""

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

        if loan.status != "active":
            raise ValueError(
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

    except Exception:
        db.session.rollback()
        raise
