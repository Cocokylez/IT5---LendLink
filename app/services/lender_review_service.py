
from sqlalchemy import select

from app.extensions import db
from app.models import Lender, User
from app.services.datetime_utils import utc_now


MAX_REJECTION_REASON_LENGTH = 1000


def require_active_admin(actor_user_id: int) -> None:
    """Require an existing, active platform administrator."""
    actor = db.session.execute(
        select(User)
        .where(User.id == actor_user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if (
        actor is None
        or not actor.is_active
        or not actor.has_role(User.ROLE_ADMIN)
    ):
        raise PermissionError(
            "Only active administrators can review lender registrations."
        )


def get_pending_lender_for_review(lender_id: int) -> Lender:
    """Lock and retrieve a lender eligible for review."""
    lender = db.session.execute(
        select(Lender)
        .where(Lender.id == lender_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if lender is None:
        raise ValueError("Lender not found.")

    if lender.status != Lender.STATUS_PENDING:
        raise ValueError(
            "Only pending lender registrations can be reviewed."
        )

    return lender


def approve_lender(
    lender_id: int,
    actor_user_id: int,
) -> Lender:
    """Approve a pending lender registration."""
    try:
        require_active_admin(actor_user_id)

        lender = get_pending_lender_for_review(lender_id)

        lender.status = Lender.STATUS_APPROVED
        lender.reviewed_at = utc_now()
        lender.reviewed_by_user_id = actor_user_id
        lender.rejection_reason = None

        db.session.commit()

        return lender

    except Exception:
        db.session.rollback()
        raise


def reject_lender(
    lender_id: int,
    actor_user_id: int,
    reason: str,
) -> Lender:
    """Reject a pending lender registration with a reason."""
    try:
        require_active_admin(actor_user_id)

        lender = get_pending_lender_for_review(lender_id)

        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("A rejection reason is required.")

        reason = reason.strip()

        if len(reason) > MAX_REJECTION_REASON_LENGTH:
            raise ValueError(
                "The rejection reason cannot exceed 1,000 characters."
            )

        lender.status = Lender.STATUS_REJECTED
        lender.reviewed_at = utc_now()
        lender.reviewed_by_user_id = actor_user_id
        lender.rejection_reason = reason

        db.session.commit()

        return lender

    except Exception:
        db.session.rollback()
        raise
