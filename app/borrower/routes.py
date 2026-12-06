from flask import abort, render_template
from flask_login import current_user, login_required

from app.borrower import borrower
from app.models import User


@borrower.route("/")
@login_required
def dashboard():
    if not current_user.is_active:
        abort(403)

    if not current_user.has_role(User.ROLE_BORROWER):
        abort(403)

    profile = current_user.borrower_profile

    if profile is None:
        abort(403)

    return render_template(
        "borrower/dashboard.html",
        profile=profile,
    )
