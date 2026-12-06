
from sqlalchemy import select

from app.extensions import db
from app.models import Lender, User


def can_manage_lender(user_id: int, lender_id: int) -> bool:
    """Return whether the user is an owner of the specified lender."""
    result = db.session.execute(
        select(Lender.id)
        .join(User, Lender.owner_user_id == User.id)
        .where(
            Lender.id == lender_id,
            User.id == user_id,
            User.role == User.ROLE_OWNER,
        )
    ).scalar_one_or_none()

    return result is not None


def require_lender_access(user_id: int, lender_id: int) -> None:
    """Raise PermissionError if the user is not the lender's owner."""
    if not can_manage_lender(user_id, lender_id):
        raise PermissionError(
            "You are not authorized to manage this lender."
        )
