
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select

from app.extensions import db
from app.models import Loan, Installment, Payment, PaymentAllocation
from app.services.authorization_service import require_lender_access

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

        payment_amount = money(amount)

        if not payment_amount.is_finite() or payment_amount <= 0:
            raise ValueError("Payment amount must be positive.")

        if (
            not isinstance(payment_date, date)
            or isinstance(payment_date, datetime)
        ):
            raise ValueError("A valid payment date is required.")

        installments = db.session.execute(
            select(Installment)
            .where(Installment.loan_id == loan.id)
            .order_by(
                Installment.due_date,
                Installment.installment_number,
            )
            .with_for_update()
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

        for installment in installments:
            balance = money(
                money(installment.amount_due)
                - money(installment.amount_paid)
            )

            if balance <= 0:
                installment.status = "paid"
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

            if installment.amount_paid >= installment.amount_due:
                installment.status = "paid"
            elif payment_date > installment.due_date:
                installment.status = "overdue"
            else:
                installment.status = "pending"

        if remaining != Decimal("0.00"):
            raise ValueError(
                "Payment could not be fully allocated. Transaction cancelled."
            )

        if all(
            money(item.amount_paid) >= money(item.amount_due)
            for item in installments
        ):
            loan.status = "completed"

        db.session.commit()
        return payment

    except Exception:
        db.session.rollback()
        raise
