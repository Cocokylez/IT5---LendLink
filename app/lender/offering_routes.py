
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.lender import lender
from app.lender.forms import LoanOfferingForm, LoanOfferingStatusForm
from app.models import Lender, LoanOffering, User
from app.services.authorization_service import approved_lender_scope
from app.services.loan_offering_service import (
    create_loan_offering,
    update_loan_offering,
    set_loan_offering_status,
)


def require_owner():
    """Restrict loan offering management to lender owners."""
    if not current_user.is_active or not current_user.has_role(User.ROLE_OWNER):
        abort(403)


def owned_lender_or_404(lender_id):
    """Retrieve a lender belonging to the current owner."""
    return db.first_or_404(
        db.select(Lender).where(
            Lender.id == lender_id,
            *approved_lender_scope(current_user.id),
        )
    )


def owned_offering_or_404(offering_id):
    """Retrieve an offering belonging to the current owner."""
    return db.first_or_404(
        db.select(LoanOffering)
        .join(LoanOffering.lender)
        .where(
            LoanOffering.id == offering_id,
            *approved_lender_scope(current_user.id),
        )
    )


def offering_form_data(form):
    """Extract validated offering fields for the backend service."""
    return {
        "name": form.name.data,
        "description": form.description.data,
        "minimum_amount": form.minimum_amount.data,
        "maximum_amount": form.maximum_amount.data,
        "monthly_interest_rate": form.monthly_interest_rate.data,
        "minimum_term_months": form.minimum_term_months.data,
        "maximum_term_months": form.maximum_term_months.data,
    }


@lender.get("/lenders/<int:lender_id>/offerings")
@login_required
def offerings(lender_id):
    require_owner()

    owned_lender = owned_lender_or_404(lender_id)

    loan_offerings = db.session.scalars(
        db.select(LoanOffering)
        .where(LoanOffering.lender_id == owned_lender.id)
        .order_by(
            LoanOffering.is_active.desc(),
            LoanOffering.name,
            LoanOffering.id,
        )
    ).all()

    return render_template(
        "lender/offerings.html",
        lender=owned_lender,
        offerings=loan_offerings,
        status_form=LoanOfferingStatusForm(),
    )


@lender.route(
    "/lenders/<int:lender_id>/offerings/create",
    methods=["GET", "POST"],
)
@login_required
def create_offering(lender_id):
    require_owner()

    owned_lender = owned_lender_or_404(lender_id)
    form = LoanOfferingForm()

    def render_page(status=200):
        return render_template(
            "lender/offering_form.html",
            lender=owned_lender,
            offering=None,
            form=form,
            page_title="Create loan offering",
        ), status

    if request.method == "POST":
        if not form.validate_on_submit():
            return render_page(400)

        try:
            create_loan_offering(
                lender_id=lender_id,
                actor_user_id=current_user.id,
                **offering_form_data(form),
            )

        except PermissionError:
            abort(404)

        except ValueError as error:
            flash(str(error), "danger")
            return render_page(400)

        except SQLAlchemyError:
            flash(
                "The loan offering could not be created. Please try again.",
                "danger",
            )
            return render_page(500)

        flash("Loan offering created successfully.", "success")

        return redirect(
            url_for("lender.offerings", lender_id=lender_id)
        )

    return render_page()


@lender.route(
    "/offerings/<int:offering_id>/edit",
    methods=["GET", "POST"],
)
@login_required
def edit_offering(offering_id):
    require_owner()

    offering = owned_offering_or_404(offering_id)
    lender_id = offering.lender_id
    owned_lender = offering.lender

    form = LoanOfferingForm(obj=offering)

    def render_page(status=200):
        return render_template(
            "lender/offering_form.html",
            lender=owned_lender,
            offering=offering,
            form=form,
            page_title="Edit loan offering",
        ), status

    if request.method == "POST":
        if not form.validate_on_submit():
            return render_page(400)

        try:
            update_loan_offering(
                offering_id=offering_id,
                actor_user_id=current_user.id,
                **offering_form_data(form),
            )

        except PermissionError:
            abort(404)

        except ValueError as error:
            flash(str(error), "danger")
            return render_page(400)

        except SQLAlchemyError:
            flash(
                "The loan offering could not be updated. Please try again.",
                "danger",
            )
            return render_page(500)

        flash("Loan offering updated successfully.", "success")

        return redirect(
            url_for("lender.offerings", lender_id=lender_id)
        )

    return render_page()


def change_offering_status(offering_id, is_active):
    require_owner()

    offering = owned_offering_or_404(offering_id)
    lender_id = offering.lender_id

    form = LoanOfferingStatusForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        set_loan_offering_status(
            offering_id=offering_id,
            actor_user_id=current_user.id,
            is_active=is_active,
        )

    except PermissionError:
        abort(404)

    except ValueError as error:
        flash(str(error), "danger")

    except SQLAlchemyError:
        flash(
            "The offering status could not be updated. Please try again.",
            "danger",
        )

    else:
        status = "activated" if is_active else "deactivated"

        flash(
            f"Loan offering {status} successfully.",
            "success",
        )

    return redirect(
        url_for("lender.offerings", lender_id=lender_id)
    )


@lender.post("/offerings/<int:offering_id>/activate")
@login_required
def activate_offering(offering_id):
    return change_offering_status(offering_id, True)


@lender.post("/offerings/<int:offering_id>/deactivate")
@login_required
def deactivate_offering(offering_id):
    return change_offering_status(offering_id, False)
