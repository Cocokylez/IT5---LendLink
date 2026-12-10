
from sqlalchemy import exists, select

from app.extensions import db
from app.models import Lender, User


def approved_lender_scope(user_id: int):
    return (
        Lender.owner_user_id == user_id,
        Lender.status == Lender.STATUS_APPROVED,
    )


def has_approved_lender(user_id: int) -> bool:
    return db.session.scalar(select(exists().where(*approved_lender_scope(user_id))))


def can_manage_lender(user_id: int, lender_id: int) -> bool:
    """Return whether the user is an active owner of the specified approved lender."""
    result = db.session.execute(
        select(Lender.id)
        .join(User, Lender.owner_user_id == User.id)
        .where(
            Lender.id == lender_id,
            *approved_lender_scope(user_id),
            User.is_active.is_(True),
            User.role == User.ROLE_OWNER,
        )
    ).scalar_one_or_none()

    return result is not None


def require_lender_access(user_id: int, lender_id: int) -> None:
    """Raise PermissionError unless the user can operate the approved lender."""
    if not can_manage_lender(user_id, lender_id):
        raise PermissionError(
            "You are not authorized to manage this lender."
        )
