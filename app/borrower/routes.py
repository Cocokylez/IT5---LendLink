
from functools import wraps
from decimal import Decimal

from flask import abort, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import select, func

from app.borrower import borrower
from app.extensions import db

from app.models import (
    User,
    Loan,
    Installment,
    Lender,
    LoanOffering,
)

from app.services.loan_warning_service import get_borrower_loan_warnings
from app.services.loan_offering_service import get_available_loan_offerings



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





@borrower.route("/lenders")
@borrower_required
def available_lenders():
    lenders = db.session.scalars(
        select(Lender)
        .where(Lender.status == "approved")
        .order_by(Lender.name, Lender.id)
    ).all()

    return render_template(
        "borrower/lenders.html",
        lenders=lenders,
    )





@borrower.route("/offerings")
@borrower_required
def available_offerings():
    lender_id = None
    selected_lender = None

    if "lender_id" in request.args:
        lender_id = request.args.get("lender_id", type=int)

        if lender_id is None or not 1 <= lender_id <= 2147483647:
            abort(400)

        selected_lender = db.session.scalar(
            select(Lender).where(
                Lender.id == lender_id,
                Lender.status == "approved",
            )
        )

        if selected_lender is None:
            abort(404)

    offerings = get_available_loan_offerings(
        lender_id=lender_id
    )

    return render_template(
        "borrower/offerings.html",
        offerings=offerings,
        selected_lender=selected_lender,
    )



@borrower.route("/offerings/<int:offering_id>")
@borrower_required
def offering_details(offering_id):
    if not 1 <= offering_id <= 2147483647:
        abort(404)

    offering = db.session.scalar(
        select(LoanOffering)
        .join(Lender, LoanOffering.lender_id == Lender.id)
        .where(
            LoanOffering.id == offering_id,
            LoanOffering.is_active.is_(True),
            Lender.status == "approved",
        )
    )

    if offering is None:
        abort(404)

    return render_template(
        "borrower/offering_details.html",
        offering=offering,
    )
