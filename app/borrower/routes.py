
from functools import wraps
from decimal import Decimal

from flask import (
    abort,
    render_template,
    request,
    flash,
    redirect,
    url_for,
    current_app,
    session,
)
from flask_login import current_user, login_required
from sqlalchemy import select, func
from sqlalchemy.exc import SQLAlchemyError
from itsdangerous import URLSafeTimedSerializer, BadData
from secrets import token_urlsafe

from app.borrower import borrower
from app.extensions import db
from app.borrower.forms import LoanApplicationForm
from app.services.datetime_utils import ph_today
from app.services.installment_status import determine_installment_status

from app.models import (
    User,
    Loan,
    Installment,
    Lender,
    LoanOffering,
)

from app.services.loan_application_service import (
    submit_loan_application,
    DuplicateLoanApplicationError,
)
from app.services.loan_warning_service import (
    get_borrower_loan_warnings,
)
from app.services.loan_offering_service import (
    get_available_loan_offerings,
    validate_loan_application,
)
from app.services.loan_calculator import calculate_loan


# BORROWER ACCESS CONTROL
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


# BORROWER DASHBOARD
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
        overdue_installment_count=warnings[
            "overdue_installment_count"
        ],
        outstanding_balance=outstanding_balance,
        warnings=warnings["warnings"],
    )


# AVAILABLE LENDERS
@borrower.route("/lenders")
@borrower_required
def available_lenders():
    lenders = db.session.scalars(
        select(Lender)
        .where(Lender.status == Lender.STATUS_APPROVED)
        .order_by(Lender.name, Lender.id)
    ).all()

    return render_template(
        "borrower/lenders.html",
        lenders=lenders,
    )


# AVAILABLE LOAN OFFERINGS
@borrower.route("/offerings")
@borrower_required
def available_offerings():
    lender_id = None
    selected_lender = None

    if "lender_id" in request.args:
        lender_id = request.args.get(
            "lender_id",
            type=int,
        )

        if lender_id is None or not 1 <= lender_id <= 2147483647:
            abort(400)

        selected_lender = db.session.scalar(
            select(Lender).where(
                Lender.id == lender_id,
                Lender.status == Lender.STATUS_APPROVED,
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


# SECURE PREVIEW TOKEN
def preview_serializer():
    return URLSafeTimedSerializer(
        current_app.secret_key,
        salt="borrower-loan-preview",
    )


# SNAPSHOT OF CURRENT OFFERING TERMS
def offering_terms(offering):
    return {
        "offering_id": offering.id,
        "lender_id": offering.lender_id,
        "offering_name": offering.name,
        "lender_name": offering.lender.name,
        "monthly_interest_rate": str(
            offering.monthly_interest_rate
        ),
        "minimum_amount": str(
            offering.minimum_amount
        ),
        "maximum_amount": str(
            offering.maximum_amount
        ),
        "minimum_term_months": offering.minimum_term_months,
        "maximum_term_months": offering.maximum_term_months,
    }


# LOAN OFFERING DETAILS AND REPAYMENT PREVIEW
@borrower.route(
    "/offerings/<int:offering_id>",
    methods=["GET", "POST"],
)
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
            Lender.status == Lender.STATUS_APPROVED,
        )
    )

    if offering is None:
        abort(404)

    form = LoanApplicationForm()

    preview = None
    preview_token = None
    preview_terms = None
    warnings = []

    if request.method == "POST":
        session.pop("borrower_preview_nonce", None)

    if form.validate_on_submit():
        try:
            offering = validate_loan_application(
                offering_id=offering_id,
                requested_amount=form.requested_amount.data,
                term_months=form.term_months.data,
            )

            calculation = calculate_loan(
                principal=form.requested_amount.data,
                monthly_interest_rate=offering.monthly_interest_rate,
                term_months=form.term_months.data,
            )

            warnings = get_borrower_loan_warnings(
                current_user.borrower_profile.id
            )["warnings"]

            terms = offering_terms(offering)

            nonce = token_urlsafe(32)

            preview_token = preview_serializer().dumps({
                "user_id": current_user.id,
                "offering_id": offering.id,
                "requested_amount": str(
                    form.requested_amount.data
                ),
                "term_months": form.term_months.data,
                "terms": terms,
                "nonce": nonce,
            })

            session["borrower_preview_nonce"] = nonce

            preview = calculation
            preview_terms = terms

        except ValueError as exc:
            flash(str(exc), "danger")

        except SQLAlchemyError:
            current_app.logger.exception(
                "Unable to generate borrower loan preview."
            )
            flash(
                "Unable to generate repayment preview. "
                "Please try again.",
                "danger",
            )

        finally:
            db.session.rollback()

    return render_template(
        "borrower/offering_details.html",
        offering=offering,
        form=form,
        preview=preview,
        preview_token=preview_token,
        preview_terms=preview_terms,
        warnings=warnings,
    )


# CONFIRM AND SUBMIT LOAN APPLICATION
@borrower.route(
    "/offerings/<int:offering_id>/confirm",
    methods=["POST"],
)
@borrower_required
def confirm_application(offering_id):
    if not 1 <= offering_id <= 2147483647:
        abort(404)

    token = request.form.get("preview_token", "")

    try:
        data = preview_serializer().loads(
            token,
            max_age=900,
        )

    except BadData:
        flash(
            "Your repayment preview is invalid or expired. "
            "Please generate a new preview.",
            "warning",
        )

        return redirect(
            url_for(
                "borrower.offering_details",
                offering_id=offering_id,
            )
        )

    if (
        data.get("user_id") != current_user.id
        or data.get("offering_id") != offering_id
    ):
        abort(403)

    nonce = session.get("borrower_preview_nonce")

    if not nonce or data.get("nonce") != nonce:
        flash(
            "Please generate a new repayment preview.",
            "warning",
        )

        return redirect(
            url_for(
                "borrower.offering_details",
                offering_id=offering_id,
            )
        )

    session.pop("borrower_preview_nonce", None)

    try:
        requested_amount = Decimal(
            data["requested_amount"]
        )

        term_months = data["term_months"]

        offering = validate_loan_application(
            offering_id=offering_id,
            requested_amount=requested_amount,
            term_months=term_months,
        )

        if offering_terms(offering) != data["terms"]:
            raise ValueError(
                "The loan offering terms have changed. "
                "Please review a new repayment preview."
            )

        submit_loan_application(
            actor_user_id=current_user.id,
            offering_id=offering_id,
            requested_amount=requested_amount,
            term_months=term_months,
            submission_nonce=nonce,
        )

        flash(
            "Your loan application has been submitted "
            "successfully and is pending review.",
            "success",
        )

    except PermissionError:
        db.session.rollback()
        abort(403)

    except DuplicateLoanApplicationError as exc:
        db.session.rollback()
        flash(str(exc), "warning")

    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Unable to submit borrower loan application."
        )

        flash(
            "Unable to submit your loan application. "
            "Please try again.",
            "danger",
        )

    return redirect(
        url_for(
            "borrower.offering_details",
            offering_id=offering_id,
        )
    )



# MY LOAN APPLICATIONS
@borrower.route("/applications")
@borrower_required
def my_applications():
    profile = current_user.borrower_profile

    applications = db.session.scalars(
        select(Loan)
        .where(
            Loan.borrower_profile_id == profile.id
        )
        .order_by(
            Loan.created_at.desc(),
            Loan.id.desc(),
        )
    ).all()

    return render_template(
        "borrower/applications.html",
        applications=applications,
    )



# BORROWER LOAN DETAILS AND REPAYMENT MONITORING
@borrower.route("/loans/<int:loan_id>")
@borrower_required
def loan_details(loan_id):
    if not 1 <= loan_id <= 2147483647:
        abort(404)

    profile = current_user.borrower_profile

    loan = db.session.scalar(
        select(Loan).where(
            Loan.id == loan_id,
            Loan.borrower_profile_id == profile.id,
        )
    )

    if loan is None:
        abort(404)

    installments = []
    payments = []
    disbursement = None

    total_repayment = Decimal("0.00")
    total_paid = Decimal("0.00")
    outstanding_balance = Decimal("0.00")

    if loan.status in ("approved", "active", "completed"):
        installments = list(loan.installments)

        total_repayment = sum(
            (item.amount_due for item in installments),
            Decimal("0.00"),
        )

        total_paid = sum(
            (item.amount_paid for item in installments),
            Decimal("0.00"),
        )

        outstanding_balance = sum(
            (
                item.outstanding_balance
                for item in installments
            ),
            Decimal("0.00"),
        )

    if loan.status in ("active", "completed"):
        disbursement = loan.disbursement

        payments = sorted(
            loan.payments,
            key=lambda payment: (
                payment.payment_date,
                payment.id,
            ),
            reverse=True,
        )

    next_installment = None
    overdue_count = 0
    installment_statuses = {
        item.id: item.status for item in installments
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
            for item in installments
        }

        unpaid_installments = [
            item for item in installments
            if item.outstanding_balance > 0
        ]

        next_installment = min(
            unpaid_installments,
            key=lambda item: (
                item.due_date,
                item.installment_number,
            ),
            default=None,
        )

        overdue_count = sum(
            status == "overdue"
            for status in installment_statuses.values()
        )

    return render_template(
        "borrower/loan_details.html",
        next_installment=next_installment,
        overdue_count=overdue_count,
        installment_statuses=installment_statuses,
        loan=loan,
        installments=installments,
        payments=payments,
        disbursement=disbursement,
        total_repayment=total_repayment,
        total_paid=total_paid,
        outstanding_balance=outstanding_balance,
    )
