from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.lender import lender
from app.lender.forms import LenderProfileForm
from app.models import Lender, Loan, User
from app.services.loan_calculator import calculate_loan


@lender.get("/")
@login_required
def dashboard():
    if not current_user.has_role(User.ROLE_OWNER):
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
    if not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    query = db.select(Lender).where(
        Lender.id == lender_id,
        Lender.owner_user_id == current_user.id,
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
    if not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    owned_lender = db.first_or_404(
        db.select(Lender).where(
            Lender.id == lender_id,
            Lender.owner_user_id == current_user.id,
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


@lender.get("/applications/<int:loan_id>")
@login_required
def application(loan_id):
    if not current_user.has_role(User.ROLE_OWNER):
        abort(403)

    loan = db.first_or_404(
        db.select(Loan)
        .join(Loan.lender)
        .where(
            Loan.id == loan_id,
            Lender.owner_user_id == current_user.id,
        )
    )

    estimate = None

    if loan.status == "pending":
        try:
            estimate = calculate_loan(
                loan.principal,
                loan.monthly_interest_rate,
                loan.term_months,
            )
        except ValueError:
            estimate = None

    return render_template(
        "lender/application.html",
        loan=loan,
        estimate=estimate,
    )