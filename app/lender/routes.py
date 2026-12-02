from flask import abort, render_template
from flask_login import current_user, login_required

from app.extensions import db
from app.lender import lender
from app.models import Lender, User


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