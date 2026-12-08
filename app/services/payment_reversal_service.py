from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.extensions import db
from app.models import (
    Loan,
    Payment,
    PaymentAllocation,
    PaymentReversal,
    Installment,
)
from app.services.authorization_service import require_lender_access
from app.services.datetime_utils import ph_today
from app.services.installment_status import determine_installment_status


CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(CENT)


def reverse_payment(
    payment_id: int,
    reason: str,
    reversed_by_user_id: int,
    as_of: date | None = None,
) -> PaymentReversal:
    """Fully reverse a payment while preserving its original records."""

    try:
        if reversed_by_user_id is None:
            raise ValueError("The reversing user is required.")

        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("A reversal reason is required.")

        # Read the loan ID first so locking follows the payment service's
        # loan-before-payment lock order.
        payment_info = db.session.execute(
            select(Payment.loan_id).where(Payment.id == payment_id)
        ).scalar_one_or_none()

        if payment_info is None:
            raise ValueError("Payment not found.")

        # Refresh previously loaded ORM objects when acquiring locks.
        loan = db.session.execute(
            select(Loan)
            .where(Loan.id == payment_info)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        if loan is None:
            raise ValueError("Loan not found.")

        payment = db.session.execute(
            select(Payment)
            .where(Payment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        if payment is None:
            raise ValueError("Payment not found.")

        require_lender_access(reversed_by_user_id, loan.lender_id)

        # Use a locking read to detect reversals committed after the
        # current transaction's initial consistent-read snapshot.
        existing_reversal = db.session.execute(
            select(PaymentReversal.id)
            .where(PaymentReversal.payment_id == payment.id)
            .with_for_update()
        ).scalar_one_or_none()

        if existing_reversal is not None:
            raise ValueError("This payment has already been reversed.")

        allocations = db.session.execute(
            select(PaymentAllocation)
            .where(PaymentAllocation.payment_id == payment.id)
            .order_by(PaymentAllocation.installment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars().all()

        if not allocations:
            raise ValueError("Payment has no recorded allocations.")

        total_allocated = sum(
            (money(item.amount) for item in allocations),
            Decimal("0.00"),
        )

        if total_allocated != money(payment.amount):
            raise ValueError(
                "Payment allocations do not match the original payment."
            )

        installment_ids = sorted({
            item.installment_id for item in allocations
        })

        # Refresh installment balances to prevent stale ORM objects
        # from overwriting payments committed by another transaction.
        installments = db.session.execute(
            select(Installment)
            .where(
                Installment.id.in_(installment_ids),
                Installment.loan_id == loan.id,
            )
            .order_by(Installment.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars().all()

        installment_map = {
            item.id: item for item in installments
        }

        if len(installment_map) != len(installment_ids):
            raise ValueError(
                "One or more allocated installments could not be found."
            )

        for allocation in allocations:
            installment = installment_map[allocation.installment_id]
            allocated_amount = money(allocation.amount)

            if money(installment.amount_paid) < allocated_amount:
                raise ValueError(
                    "Reversal would make an installment balance invalid."
                )

            installment.amount_paid = money(
                money(installment.amount_paid) - allocated_amount
            )

        # Use the Philippine business date.
        today = as_of or ph_today()

        # Apply the shared installment status rules.
        for installment in installments:
            installment.status = determine_installment_status(
                amount_due=installment.amount_due,
                amount_paid=installment.amount_paid,
                due_date=installment.due_date,
                as_of=today,
            )

        # Reopen the loan and clear its completion timestamp.
        if any(
            money(item.amount_paid) < money(item.amount_due)
            for item in installments
        ):
            loan.status = "active"
            loan.completed_at = None

        reversal = PaymentReversal(
            payment_id=payment.id,
            reason=reason.strip(),
            reversed_by_user_id=reversed_by_user_id,
        )

        db.session.add(reversal)
        db.session.commit()

        return reversal

    except Exception:
        db.session.rollback()
        raise
