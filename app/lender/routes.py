from datetime import date, timezone

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.lender import lender
from app.lender.forms import (
    PH_TIME,
    ApproveLoanForm,
    DisburseLoanForm,
    LenderProfileForm,
    RejectLoanForm,
    ph_now,
)
from app.models import Lender, Loan, User
from app.services.authorization_service import approved_lender_scope
from app.services.disbursement_service import record_disbursement
from app.services.datetime_utils import ph_today
from app.services.installment_status import determine_installment_status
from app.services.loan_approval_service import approve_loan
from app.services.loan_calculator import add_months, calculate_loan
from app.services.loan_rejection_service import reject_loan


@lender.get("/")
@login_required
def dashboard():
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    lenders = db.session.scalars(
        db.select(Lender)
        .where(Lender.owner_user_id == current_user.id)
        .order_by(Lender.name)
    ).all()

    return render_template("lender/dashboard.html", lenders=lenders)


@lender.route("/lenders/<int:lender_id>/profile", methods=["GET", "POST"])
@login_required
def profile(lender_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    query = db.select(Lender).where(
        Lender.id == lender_id,
        *approved_lender_scope(current_user.id),
    )

    if request.method == "POST":
        query = query.with_for_update()

    owned_lender = db.first_or_404(query)
    form = LenderProfileForm(obj=owned_lender)

    if request.method == "POST":
        if not form.validate_on_submit():
            if form.csrf_token.errors:
                flash("The form expired. Please try again.", "danger")
            return render_template("lender/profile.html", form=form), 400

        description = (form.description.data or "").strip()

        if len(description.encode("utf-8")) > 65535:
            form.description.errors.append("The description is too long.")
            return render_template("lender/profile.html", form=form), 400

        owned_lender.name = form.name.data.strip()
        owned_lender.description = description or None

        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("The profile could not be saved. Please try again.", "danger")
            return render_template("lender/profile.html", form=form), 500

        flash("Lender profile updated.", "success")
        return redirect(url_for("lender.profile", lender_id=lender_id))

    return render_template("lender/profile.html", form=form)


@lender.get("/lenders/<int:lender_id>/applications")
@login_required
def applications(lender_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    owned_lender = db.first_or_404(
        db.select(Lender).where(
            Lender.id == lender_id,
            *approved_lender_scope(current_user.id),
        )
    )

    loans = db.session.scalars(
        db.select(Loan)
        .where(Loan.lender_id == owned_lender.id)
        .options(joinedload(Loan.borrower))
        .order_by(Loan.created_at.desc(), Loan.id.desc())
    ).all()

    return render_template(
        "lender/applications.html",
        lender=owned_lender,
        applications=loans,
    )


def owned_loan_or_404(loan_id):
    """Load a loan only if it belongs to one of the current owner's lenders."""
    return db.first_or_404(
        db.select(Loan)
        .join(Loan.lender)
        .where(
            Loan.id == loan_id,
            *approved_lender_scope(current_user.id),
        )
    )


def as_ph_time(value):
    """Times are saved in UTC; MySQL and SQLite give them back without a timezone."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(PH_TIME)


def render_application(
    loan, approve_form=None, reject_form=None, disburse_form=None, status=200
):
    estimate = None
    released_at = None

    if loan.status == "pending":
        # formdata=None keeps these fresh forms from reading the other
        # form's POST data when the page is shown again after an error.
        if approve_form is None:
            approve_form = ApproveLoanForm(
                formdata=None,
                data={
                    "principal": loan.principal,
                    "monthly_interest_rate": loan.monthly_interest_rate,
                    "term_months": loan.term_months,
                    "first_due_date": add_months(date.today(), 1),
                },
            )

        if reject_form is None:
            reject_form = RejectLoanForm(formdata=None)

        try:
            estimate = calculate_loan(
                loan.principal,
                loan.monthly_interest_rate,
                loan.term_months,
            )
        except ValueError:
            estimate = None

    elif loan.status == "approved" and loan.disbursement is None:
        if disburse_form is None:
            disburse_form = DisburseLoanForm(
                formdata=None,
                data={"amount": loan.principal, "disbursed_at": ph_now()},
            )

    if loan.disbursement is not None:
        released_at = as_ph_time(loan.disbursement.disbursed_at)

        # The saved status only changes when a payment is recorded or reversed.
    # For an active loan, work it out for today (Philippine date) with the
    # same rule the payment page, the borrower page and the reports use.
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

    page = render_template(
        "lender/application.html",
        loan=loan,
        estimate=estimate,
        approve_form=approve_form,
        reject_form=reject_form,
        disburse_form=disburse_form,
        released_at=released_at,
        installment_statuses=installment_statuses,
    )
    return page, status


@lender.get("/applications/<int:loan_id>")
@login_required
def application(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    return render_application(owned_loan_or_404(loan_id))


@lender.post("/applications/<int:loan_id>/approve")
@login_required
def approve_application(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)
    form = ApproveLoanForm()

    if not form.validate_on_submit():
        if form.csrf_token.errors:
            flash("The form expired. Please try again.", "danger")
        return render_application(loan, approve_form=form, status=400)

    try:
        approve_loan(
            loan_id=loan_id,
            actor_user_id=current_user.id,
            approved_principal=form.principal.data,
            monthly_interest_rate=form.monthly_interest_rate.data,
            term_months=form.term_months.data,
            first_due_date=form.first_due_date.data,
        )
    except PermissionError:
        abort(404)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))
    except SQLAlchemyError:
        flash("The application could not be approved. Please try again.", "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))

    flash("Application approved. The repayment schedule has been created.", "success")
    return redirect(url_for("lender.application", loan_id=loan_id))


@lender.post("/applications/<int:loan_id>/reject")
@login_required
def reject_application(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)
    form = RejectLoanForm()

    if not form.validate_on_submit():
        if form.csrf_token.errors:
            flash("The form expired. Please try again.", "danger")
        return render_application(loan, reject_form=form, status=400)

    try:
        reject_loan(
            loan_id=loan_id,
            actor_user_id=current_user.id,
            reason=form.reason.data,
        )
    except PermissionError:
        abort(404)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))
    except SQLAlchemyError:
        flash("The application could not be rejected. Please try again.", "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))

    flash("Application rejected.", "success")
    return redirect(url_for("lender.application", loan_id=loan_id))


@lender.post("/applications/<int:loan_id>/disburse")
@login_required
def disburse_application(loan_id):
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = owned_loan_or_404(loan_id)
    form = DisburseLoanForm()

    if not form.validate_on_submit():
        if form.csrf_token.errors:
            flash("The form expired. Please try again.", "danger")
        return render_application(loan, disburse_form=form, status=400)

    # The owner types Philippine time; the database keeps UTC like the rest of the app.
    released_at = form.disbursed_at.data.replace(tzinfo=PH_TIME).astimezone(timezone.utc)

    try:
        record_disbursement(
            loan_id=loan_id,
            amount=form.amount.data,
            disbursed_at=released_at,
            recorded_by_user_id=current_user.id,
            reference_number=form.reference_number.data,
        )
    except PermissionError:
        abort(404)
    except ValueError as error:
        flash(str(error), "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))
    except SQLAlchemyError:
        flash("The disbursement could not be recorded. Please try again.", "danger")
        return redirect(url_for("lender.application", loan_id=loan_id))

    flash("Disbursement recorded. The loan is now active.", "success")
    return redirect(url_for("lender.application", loan_id=loan_id))