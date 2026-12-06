
from datetime import date
from decimal import Decimal

import pytest

from app.models import Loan, User
from app.services.loan_approval_service import approve_loan
from app.services.loan_rejection_service import reject_loan


def test_reject_pending_loan(session, pending_loan, active_loan):
    loan = reject_loan(
        loan_id=pending_loan,
        actor_user_id=active_loan["owner_user_id"],
        reason="Insufficient supporting documents",
    )

    assert loan.status == "rejected"
    assert loan.rejection_reason == "Insufficient supporting documents"


def test_rejection_reason_is_required(
    session, pending_loan, active_loan
):
    with pytest.raises(ValueError, match="rejection reason is required"):
        reject_loan(
            loan_id=pending_loan,
            actor_user_id=active_loan["owner_user_id"],
            reason="   ",
        )

    session.expire_all()
    loan = session.get(Loan, pending_loan)

    assert loan.status == "pending"
    assert loan.rejection_reason is None


def test_approved_loan_cannot_be_rejected(
    session, approved_loan_for_rejection, active_loan
):
    with pytest.raises(ValueError, match="Only pending loans"):
        reject_loan(
            loan_id=approved_loan_for_rejection,
            actor_user_id=active_loan["owner_user_id"],
            reason="Test rejection",
        )


def test_other_user_cannot_reject_loan(
    session, pending_loan
):
    other_user = User(
        email="unauthorized-rejection@example.com",
        password_hash="test-hash",
        role="borrower",
    )
    session.add(other_user)
    session.commit()

    with pytest.raises(PermissionError, match="not authorized"):
        reject_loan(
            loan_id=pending_loan,
            actor_user_id=other_user.id,
            reason="Unauthorized rejection",
        )

    session.expire_all()
    loan = session.get(Loan, pending_loan)

    assert loan.status == "pending"
    assert loan.rejection_reason is None


@pytest.fixture
def approved_loan_for_rejection(
    session, pending_loan, active_loan
):
    approve_loan(
        loan_id=pending_loan,
        actor_user_id=active_loan["owner_user_id"],
        approved_principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2"),
        term_months=6,
        first_due_date=date(2026, 12, 31),
    )

    return pending_loan
