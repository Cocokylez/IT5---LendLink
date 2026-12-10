
from flask import (
    abort,
    flash,
    redirect,
    render_template,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import case, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.admin import admin
from app.admin.forms import (
    ApproveLenderForm,
    RejectLenderForm,
)
from app.extensions import db
from app.models import Lender, User
from app.services.lender_review_service import (
    approve_lender,
    reject_lender,
)


def require_admin():
    """Restrict access to active platform administrators."""
    if not current_user.is_active:
        abort(403)

    if not current_user.has_role(User.ROLE_ADMIN):
        abort(403)


def get_lender_or_404(lender_id):
    """Retrieve a lender registration and its review information."""
    lender = db.session.execute(
        select(Lender)
        .options(
            joinedload(Lender.owner),
            joinedload(Lender.reviewed_by),
        )
        .where(Lender.id == lender_id)
    ).scalar_one_or_none()

    if lender is None:
        abort(404)

    return lender


def render_lender_review(
    lender,
    approve_form=None,
    reject_form=None,
):
    """Render the lender registration review page."""
    if approve_form is None:
        approve_form = ApproveLenderForm()

    if reject_form is None:
        reject_form = RejectLenderForm()

    return render_template(
        "admin/lender_review.html",
        lender=lender,
        approve_form=approve_form,
        reject_form=reject_form,
    )


@admin.route("/", methods=["GET"])
@login_required
def dashboard():
    require_admin()

    status_order = case(
        (Lender.status == Lender.STATUS_PENDING, 0),
        (Lender.status == Lender.STATUS_APPROVED, 1),
        (Lender.status == Lender.STATUS_REJECTED, 2),
        else_=3,
    )

    lenders = db.session.execute(
        select(Lender)
        .options(joinedload(Lender.owner))
        .order_by(
            status_order,
            Lender.created_at.desc(),
            Lender.id.desc(),
        )
    ).scalars().all()

    counts = {
        "total": len(lenders),
        "pending": 0,
        "approved": 0,
        "rejected": 0,
    }

    for lender in lenders:
        if lender.status in Lender.VALID_STATUSES:
            counts[lender.status] += 1

    return render_template(
        "admin/dashboard.html",
        lenders=lenders,
        counts=counts,
    )


@admin.route("/lenders/<int:lender_id>", methods=["GET"])
@login_required
def lender_review(lender_id):
    require_admin()

    lender = get_lender_or_404(lender_id)

    return render_lender_review(lender)


@admin.route(
    "/lenders/<int:lender_id>/approve",
    methods=["POST"],
)
@login_required
def approve_registration(lender_id):
    require_admin()

    lender = get_lender_or_404(lender_id)

    if lender.status != Lender.STATUS_PENDING:
        flash(
            "Only pending lender registrations can be reviewed.",
            "warning",
        )
        return redirect(
            url_for(
                "admin.lender_review",
                lender_id=lender_id,
            )
        )

    form = ApproveLenderForm()

    if not form.validate_on_submit():
        abort(400)

    try:
        approve_lender(
            lender_id=lender_id,
            actor_user_id=current_user.id,
        )

    except PermissionError:
        abort(403)

    except ValueError as exc:
        flash(str(exc), "warning")

    except SQLAlchemyError:
        flash(
            "The lender could not be approved. Please try again.",
            "danger",
        )

    else:
        flash(
            "Lender registration approved successfully.",
            "success",
        )

    return redirect(
        url_for(
            "admin.lender_review",
            lender_id=lender_id,
        )
    )


@admin.route(
    "/lenders/<int:lender_id>/reject",
    methods=["POST"],
)
@login_required
def reject_registration(lender_id):
    require_admin()

    lender = get_lender_or_404(lender_id)

    if lender.status != Lender.STATUS_PENDING:
        flash(
            "Only pending lender registrations can be reviewed.",
            "warning",
        )
        return redirect(
            url_for(
                "admin.lender_review",
                lender_id=lender_id,
            )
        )

    form = RejectLenderForm()

    if not form.validate_on_submit():
        return render_lender_review(
            lender,
            reject_form=form,
        ), 400

    try:
        reject_lender(
            lender_id=lender_id,
            actor_user_id=current_user.id,
            reason=form.reason.data,
        )

    except PermissionError:
        abort(403)

    except ValueError as exc:
        flash(str(exc), "warning")

    except SQLAlchemyError:
        flash(
            "The lender could not be rejected. Please try again.",
            "danger",
        )

    else:
        flash(
            "Lender registration rejected successfully.",
            "success",
        )

    return redirect(
        url_for(
            "admin.lender_review",
            lender_id=lender_id,
        )
    )
