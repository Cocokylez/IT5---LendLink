from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.extensions import db
from app.models import Disbursement, Installment, Loan, Payment
from app.services.authorization_service import require_lender_access
from app.services.datetime_utils import ph_today


def get_lender_report(
    lender_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    as_of: date | None = None,
    *,
    actor_user_id: int,
) -> dict:
    """
    Return financial reporting totals for one lender.

    Collection date filters apply only to recorded collections.
    Disbursement and repayment totals include completed loans.
    """

    require_lender_access(actor_user_id, lender_id)

    if start_date and end_date and start_date > end_date:
        raise ValueError("Start date cannot be after end date.")

    as_of = as_of or ph_today()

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

    principal_disbursed_query = (
        select(func.coalesce(func.sum(Disbursement.amount), 0))
        .join(Loan, Disbursement.loan_id == Loan.id)
        .where(Loan.lender_id == lender_id)
    )

    repayment_receivable_query = (
        select(func.coalesce(func.sum(Installment.amount_due), 0))
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.lender_id == lender_id,
            Loan.disbursement.has(),
        )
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

    overdue_summary_query = (
        select(
            func.count(Installment.id),
            func.coalesce(
                func.sum(
                    Installment.amount_due - Installment.amount_paid
                ),
                0,
            ),
        )
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.lender_id == lender_id,
            Loan.status == "active",
            Installment.due_date < as_of,
            Installment.amount_due > Installment.amount_paid,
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

    principal_disbursed = (
        db.session.scalar(principal_disbursed_query) or Decimal("0")
    )

    repayment_receivable = (
        db.session.scalar(repayment_receivable_query) or Decimal("0")
    )

    outstanding_balance = (
        db.session.scalar(outstanding_query) or Decimal("0")
    )

    total_collections = (
        db.session.scalar(payment_query) or Decimal("0")
    )

    overdue_count, overdue_balance = db.session.execute(
        overdue_summary_query
    ).one()

    return {
        "total_loans": total_loans,
        "active_loans": active_loans,
        "completed_loans": completed_loans,
        "pending_applications": pending_applications,
        "total_principal_disbursed": Decimal(str(principal_disbursed)),
        "total_repayment_receivable": Decimal(str(repayment_receivable)),
        "outstanding_balance": Decimal(str(outstanding_balance)),
        "total_collections": Decimal(str(total_collections)),
        "overdue_installment_count": overdue_count,
        "total_overdue_balance": Decimal(str(overdue_balance)),
    }


def get_overdue_installments(
    lender_id: int,
    as_of: date | None = None,
    *,
    actor_user_id: int,
) -> list[dict]:
    """
    Return overdue, unpaid installments for one lender.

    This function is read-only and does not update installment statuses.
    """

    as_of = as_of or ph_today()

    require_lender_access(actor_user_id, lender_id)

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
