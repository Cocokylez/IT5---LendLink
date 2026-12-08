from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.extensions import db
from app.models import Installment, Loan, Payment


def get_lender_report(
    lender_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> dict:
    """
    Return reporting totals for one lender.

    Optional dates filter payment collections only.
    """

    if start_date and end_date and start_date > end_date:
        raise ValueError("Start date cannot be after end date.")

    loan_query = select(func.count(Loan.id)).where(
        Loan.lender_id == lender_id
    )

    active_query = select(func.count(Loan.id)).where(
        Loan.lender_id == lender_id,
        Loan.status == "active",
    )

    completed_query = select(func.count(Loan.id)).where(
        Loan.lender_id == lender_id,
        Loan.status == "completed",
    )

    pending_query = select(func.count(Loan.id)).where(
        Loan.lender_id == lender_id,
        Loan.status == "pending",
    )

    outstanding_query = (
        select(
            func.coalesce(
                func.sum(
                    Installment.amount_due - Installment.amount_paid
                ),
                0,
            )
        )
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.lender_id == lender_id,
            Loan.status == "active",
        )
    )

    payment_query = (
        select(func.coalesce(func.sum(Payment.amount), 0))
        .join(Loan, Payment.loan_id == Loan.id)
        .where(
            Loan.lender_id == lender_id,
            ~Payment.reversal.has(),
        )
    )

    if start_date:
        payment_query = payment_query.where(
            Payment.payment_date >= start_date
        )

    if end_date:
        payment_query = payment_query.where(
            Payment.payment_date <= end_date
        )

    total_loans = db.session.scalar(loan_query) or 0
    active_loans = db.session.scalar(active_query) or 0
    completed_loans = db.session.scalar(completed_query) or 0
    pending_applications = db.session.scalar(pending_query) or 0

    outstanding_balance = db.session.scalar(outstanding_query) or Decimal("0")
    total_collections = db.session.scalar(payment_query) or Decimal("0")

    return {
        "total_loans": total_loans,
        "active_loans": active_loans,
        "completed_loans": completed_loans,
        "pending_applications": pending_applications,
        "outstanding_balance": Decimal(str(outstanding_balance)),
        "total_collections": Decimal(str(total_collections)),
    }


def get_overdue_installments(
    lender_id: int,
    as_of: date | None = None,
) -> list[dict]:
    """
    Return overdue, unpaid installments for one lender.

    This function is read-only and does not update installment statuses.
    """

    as_of = as_of or date.today()

    installments = db.session.execute(
        select(Installment)
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.lender_id == lender_id,
            Loan.status == "active",
            Installment.due_date < as_of,
            Installment.amount_due > Installment.amount_paid,
        )
        .order_by(Installment.due_date, Installment.id)
    ).scalars().all()

    return [
        {
            "installment_id": installment.id,
            "loan_id": installment.loan_id,
            "installment_number": installment.installment_number,
            "due_date": installment.due_date,
            "amount_due": Decimal(str(installment.amount_due)),
            "amount_paid": Decimal(str(installment.amount_paid)),
            "outstanding_balance": Decimal(
                str(installment.outstanding_balance)
            ),
        }
        for installment in installments
    ]
