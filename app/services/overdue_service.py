
from datetime import date

from sqlalchemy import select

from app.extensions import db
from app.models import Installment, Lender, Loan
from app.services.datetime_utils import ph_today
from app.services.installment_status import determine_installment_status


def update_overdue_statuses(as_of: date | None = None) -> int:
    """
    Update installment statuses based on their due dates.

    Returns the number of installments whose status changed.
    Does not charge late fees or modify payment amounts.
    """

    as_of = as_of or ph_today()
    changed = 0

    try:
        installments = db.session.execute(
            select(Installment)
            .join(Loan, Installment.loan_id == Loan.id)
            .join(Loan.lender)
            .where(
                Loan.status == "active",
                Lender.status == Lender.STATUS_APPROVED,
            )
            .order_by(Installment.due_date, Installment.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars().all()

        for installment in installments:
            new_status = determine_installment_status(
                amount_due=installment.amount_due,
                amount_paid=installment.amount_paid,
                due_date=installment.due_date,
                as_of=as_of,
            )

            if installment.status != new_status:
                installment.status = new_status
                changed += 1

        db.session.commit()
        return changed

    except Exception:
        db.session.rollback()
        raise
