
from functools import wraps
from decimal import Decimal

from flask import abort, render_template
from flask_login import current_user, login_required
from sqlalchemy import select, func

from app.borrower import borrower
from app.extensions import db
from app.models import User, Loan, Installment
from app.services.loan_warning_service import get_borrower_loan_warnings


def borrower_required(view):
    @wraps(view)
    @login_required
    def wrapped_view(*args, **kwargs):
        if not current_user.is_active:
            abort(403)

        if not current_user.has_role(User.ROLE_BORROWER):
            abort(403)

        if current_user.borrower_profile is None:
            abort(403)

        return view(*args, **kwargs)

    return wrapped_view


@borrower.route("/")
@borrower_required
def dashboard():
    profile = current_user.borrower_profile

    warnings = get_borrower_loan_warnings(profile.id)

    pending_count = db.session.scalar(
        select(func.count(Loan.id)).where(
            Loan.borrower_profile_id == profile.id,
            Loan.status == "pending",
        )
    )

    outstanding_balance = db.session.scalar(
        select(
            func.sum(
                Installment.amount_due - Installment.amount_paid
            )
        )
        .join(Loan, Installment.loan_id == Loan.id)
        .where(
            Loan.borrower_profile_id == profile.id,
            Loan.status == "active",
        )
    )

    if outstanding_balance is None:
        outstanding_balance = Decimal("0.00")

    return render_template(
        "borrower/dashboard.html",
        profile=profile,
        active_loan_count=warnings["active_loan_count"],
        pending_count=pending_count,
        overdue_installment_count=warnings["overdue_installment_count"],
        outstanding_balance=outstanding_balance,
        warnings=warnings["warnings"],
    )
