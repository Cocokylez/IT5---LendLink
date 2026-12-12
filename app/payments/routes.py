from secrets import token_urlsafe

from flask import abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.models import Lender, Loan, Payment, PaymentAllocation, PaymentReversal, User
from app.payments import payments
from app.payments.forms import RecordPaymentForm, ReversePaymentForm
from app.services.authorization_service import (
    approved_lender_scope,
    has_approved_lender,
)
from app.services.datetime_utils import ph_today
from app.services.installment_status import determine_installment_status
from app.services.payment_service import (
    DuplicatePaymentError,
    InactiveLoanPaymentError,
    record_payment,
)
from app.services.payment_reversal_service import reverse_payment


def owned_loan_or_404(loan_id):
    """Return a loan only if it belongs to the current owner."""
    return db.first_or_404(
        db.select(Loan)
        .join(Loan.lender)
        .where(
            Loan.id == loan_id,
            *approved_lender_scope(current_user.id),
        )
    )


@payments.get("/")
@login_required
def dashboard():
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    if not has_approved_lender(current_user.id):
        abort(403)

    loans = db.session.scalars(
        db.select(Loan)
        .join(Loan.lender)
        .where(
            *approved_lender_scope(current_user.id),
            Loan.status == "active",
        )
        .options(
            joinedload(Loan.borrower),
            joinedload(Loan.lender),
        )
        .order_by(Loan.created_at.desc(), Loan.id.desc())
    ).all()

    return render_template(
        "payments/dashboard.html",
        loans=loans,
    )


@payments.get("/loan/<int:loan_id>")
@login_required
def loan_detail(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)

    # The saved status only changes when a payment is recorded or reversed.
    # For an active loan, work it out for today (Philippine date) with the
    # same rule the borrower page and the reports use.
    installment_statuses = {
        item.id: item.status for item in loan.installments
    }

    if loan.status == "active":
        today = ph_today()

        installment_statuses = {
            item.id: determine_installment_status(
                item.amount_due,
                item.amount_paid,
                item.due_date,
                as_of=today,
            )
            for item in loan.installments
        }

    return render_template(
        "payments/loan_detail.html",
        loan=loan,
        installment_statuses=installment_statuses,
    )


@payments.route("/loan/<int:loan_id>/record", methods=["GET", "POST"])
@login_required
def record(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)
    form = RecordPaymentForm()

    if form.validate_on_submit():
        try:
            record_payment(
                loan_id=loan.id,
                amount=form.amount.data,
                payment_date=form.payment_date.data,
                recorded_by_user_id=current_user.id,
                reference_number=form.reference_number.data,
                notes=form.notes.data,
                submission_token=form.submission_token.data,
            )
        except PermissionError:
            abort(404)
        except DuplicatePaymentError:
            # The same form was sent again (double-click, retry, back button).
            flash("This payment was already recorded.", "info")
            return redirect(url_for("payments.loan_detail", loan_id=loan_id))
        except InactiveLoanPaymentError as error:
            flash(str(error), "warning")
            return redirect(url_for("payments.loan_detail", loan_id=loan_id))
        except ValueError as error:
            flash(str(error), "danger")
            return render_template(
                "payments/record.html",
                loan=loan,
                form=form,
            ), 400
        except SQLAlchemyError:
            flash("The payment could not be recorded. Please try again.", "danger")
            return render_template(
                "payments/record.html",
                loan=loan,
                form=form,
            ), 500

        flash("Payment recorded successfully.", "success")
        return redirect(url_for("payments.loan_detail", loan_id=loan_id))

    if loan.status != "active":
        flash("Payments can only be recorded for active loans.", "warning")
        return redirect(url_for("payments.loan_detail", loan_id=loan_id))

    if form.is_submitted() and (
        form.csrf_token.errors or form.submission_token.errors
    ):
        flash("The form expired. Please try again.", "danger")

    # A newly opened form, or one sent without a valid token, gets a fresh
    # one-time token. A form sent back with an error keeps its token,
    # because nothing was recorded.
    if form.submission_token.errors or not form.submission_token.data:
        form.submission_token.data = token_urlsafe(32)

    return render_template(
        "payments/record.html",
        loan=loan,
        form=form,
    ), 400 if form.is_submitted() else 200


@payments.get("/loan/<int:loan_id>/history")
@login_required
def history(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)

    payment_records = db.session.scalars(
        db.select(Payment)
        .where(Payment.loan_id == loan.id)
        .options(
            joinedload(Payment.recorded_by),
            joinedload(Payment.reversal).joinedload(
                PaymentReversal.reversed_by
            ),
            selectinload(Payment.allocations).joinedload(
                PaymentAllocation.installment
            ),
        )
        .order_by(Payment.payment_date.desc(), Payment.id.desc())
    ).all()

    return render_template(
        "payments/history.html",
        loan=loan,
        payment_records=payment_records,
    )

@payments.route(
    "/payment/<int:payment_id>/reverse",
    methods=["GET", "POST"],
)
@login_required
def reverse(payment_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    payment = db.first_or_404(
        db.select(Payment)
        .join(Payment.loan)
        .join(Loan.lender)
        .where(
            Payment.id == payment_id,
            *approved_lender_scope(current_user.id),
        )
    )
    loan = payment.loan

    if payment.reversal is not None:
        flash("This payment has already been reversed.", "warning")
        return redirect(
            url_for("payments.history", loan_id=loan.id)
        )

    form = ReversePaymentForm()

    if form.validate_on_submit():
        try:
            reverse_payment(
                payment_id=payment.id,
                reason=form.reason.data,
                reversed_by_user_id=current_user.id,
            )
        except PermissionError:
            abort(404)
        except ValueError as error:
            flash(str(error), "danger")
            return redirect(
                url_for("payments.history", loan_id=loan.id)
            )
        except SQLAlchemyError:
            flash(
                "The payment could not be reversed. Please try again.",
                "danger",
            )
            return redirect(
                url_for("payments.history", loan_id=loan.id)
            )

        flash("Payment reversed successfully.", "success")
        return redirect(
            url_for("payments.history", loan_id=loan.id)
        )

    if form.is_submitted() and form.csrf_token.errors:
        flash("The form expired. Please try again.", "danger")

    return render_template(
        "payments/reverse.html",
        loan=loan,
        payment=payment,
        form=form,
    ), 400 if form.is_submitted() else 200
