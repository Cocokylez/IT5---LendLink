
from functools import wraps

from flask import abort, render_template
from flask_login import current_user, login_required

from app.borrower import borrower
from app.models import User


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

    return render_template(
        "borrower/dashboard.html",
        profile=profile,
    )
