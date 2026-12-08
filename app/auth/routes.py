from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_user, logout_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import auth
from app.auth.forms import LoginForm, RegistrationForm
from app.extensions import db
from app.models import BorrowerProfile, User


DUPLICATE_EMAIL_MESSAGE = "An account with this email already exists."


def find_user_by_email(email):
    return db.session.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()


def role_dashboard_endpoint(user):
    """Return the landing page endpoint for the given user's role."""
    if user.has_role(User.ROLE_OWNER):
        return "lender.dashboard"

    return "borrower.dashboard"


@auth.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for(role_dashboard_endpoint(current_user)))

    form = LoginForm()

    if form.validate_on_submit():
        user = find_user_by_email(form.email.data)

        if user is None or not user.check_password(form.password.data):
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html", form=form)

        if not user.is_active:
            flash("This account is inactive. Contact the administrator.", "danger")
            return render_template("auth/login.html", form=form)

        login_user(user)
        flash("You have logged in successfully.", "success")

        # Deliberately ignore any ?next= parameter: redirecting to a
        # user-supplied URL is an open-redirect risk, so the destination
        # is decided only by the authenticated user's role.
        return redirect(url_for(role_dashboard_endpoint(user)))

    return render_template("auth/login.html", form=form)


@auth.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for(role_dashboard_endpoint(current_user)))

    form = RegistrationForm()

    if form.validate_on_submit():
        email = form.email.data

        if find_user_by_email(email) is not None:
            form.email.errors.append(DUPLICATE_EMAIL_MESSAGE)
            return render_template("auth/register.html", form=form)

        user = User(
            email=email,
            role=User.ROLE_BORROWER,
        )
        user.set_password(form.password.data)

        profile = BorrowerProfile(
            first_name=form.first_name.data,
            last_name=form.last_name.data,
            phone=form.phone.data or None,
            address=form.address.data or None,
            user=user,
        )

        try:
            db.session.add(user)
            db.session.add(profile)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            if find_user_by_email(email) is None:
                raise
            form.email.errors.append(DUPLICATE_EMAIL_MESSAGE)
            return render_template("auth/register.html", form=form)

        flash("Your account has been created. You can now log in.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form=form)


@auth.route("/logout", methods=["POST"])
def logout():
    if current_user.is_authenticated:
        logout_user()
        flash("You have logged out.", "success")

    return redirect(url_for("auth.login"))
