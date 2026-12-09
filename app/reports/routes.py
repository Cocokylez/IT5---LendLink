from datetime import date

from flask import abort, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import Lender, User
from app.reports import reports
from app.services.authorization_service import require_lender_access
from app.services.datetime_utils import ph_today
from app.services.reporting_service import (
    get_lender_report,
    get_overdue_installments,
)


@reports.route("/")
@login_required
def dashboard():
    if not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    lenders = db.session.execute(
        select(Lender)
        .where(Lender.owner_user_id == current_user.id)
        .order_by(Lender.name)
    ).scalars().all()

    if not lenders:
        return render_template(
            "reports/dashboard.html",
            lenders=[],
            selected_lender=None,
            report=None,
            overdue_installments=[],
            start_date="",
            end_date="",
        )

    lender_id_value = request.args.get("lender_id")

    if lender_id_value:
        try:
            lender_id = int(lender_id_value)
        except ValueError:
            abort(400)

        selected_lender = next(
            (lender for lender in lenders if lender.id == lender_id),
            None,
        )

        if selected_lender is None:
            abort(404)
    else:
        selected_lender = lenders[0]

    start_date_value = request.args.get("start_date", "")
    end_date_value = request.args.get("end_date", "")

    try:
        start_date = (
            date.fromisoformat(start_date_value)
            if start_date_value else None
        )
        end_date = (
            date.fromisoformat(end_date_value)
            if end_date_value else None
        )
    except ValueError:
        abort(400)

    try:
        require_lender_access(current_user.id, selected_lender.id)
    except PermissionError:
        abort(403)

    reporting_date = ph_today()

    try:
        report = get_lender_report(
            selected_lender.id,
            start_date=start_date,
            end_date=end_date,
            as_of=reporting_date,
        )
    except ValueError:
        abort(400)

    overdue_installments = get_overdue_installments(
        selected_lender.id,
        as_of=reporting_date,
    )

    return render_template(
        "reports/dashboard.html",
        lenders=lenders,
        selected_lender=selected_lender,
        report=report,
        overdue_installments=overdue_installments,
        start_date=start_date_value,
        end_date=end_date_value,
    )