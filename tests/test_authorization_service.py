
import pytest

from app.models import User
from app.services.authorization_service import (
    can_manage_lender,
    require_lender_access,
)


def test_owner_can_manage_own_lender(active_loan):
    assert can_manage_lender(
        active_loan["owner_user_id"],
        1,
    ) is True


def test_other_user_cannot_manage_lender(session, active_loan):
    other_user = User(
        email="other@example.com",
        password_hash="test-hash",
        role="borrower",
    )
    session.add(other_user)
    session.commit()

    assert can_manage_lender(
        other_user.id,
        1,
    ) is False


def test_nonexistent_lender_is_denied(active_loan):
    assert can_manage_lender(
        active_loan["owner_user_id"],
        99999,
    ) is False


def test_owner_passes_access_check(active_loan):
    require_lender_access(
        active_loan["owner_user_id"],
        1,
    )


def test_unauthorized_user_raises_permission_error(session, active_loan):
    other_user = User(
        email="unauthorized@example.com",
        password_hash="test-hash",
        role="borrower",
    )
    session.add(other_user)
    session.commit()

    with pytest.raises(PermissionError):
        require_lender_access(
            other_user.id,
            1,
        )
