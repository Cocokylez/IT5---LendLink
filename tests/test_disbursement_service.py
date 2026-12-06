
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.extensions import db
from app.models import Disbursement, Loan, User
from app.services.disbursement_service import record_disbursement
from app.services.loan_approval_service import approve_loan


@pytest.fixture
def approved_loan(session, pending_loan, active_loan):
    loan_id = pending_loan

    approve_loan(
        loan_id=loan_id,
        actor_user_id=active_loan["owner_user_id"],
        approved_principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2"),
        term_months=6,
        first_due_date=date(2026, 12, 31),
    )

    return loan_id


def test_disbursement_activates_approved_loan(
    session, approved_loan, active_loan
):
    disbursement = record_disbursement(
        loan_id=approved_loan,
        amount=Decimal("10000.00"),
        disbursed_at=datetime(
            2026, 11, 29, 10, 0, tzinfo=timezone.utc
        ),
        recorded_by_user_id=active_loan["owner_user_id"],
        reference_number="DISB-001",
    )

    loan = session.get(Loan, approved_loan)

    assert disbursement.amount == Decimal("10000.00")
    assert disbursement.reference_number == "DISB-001"
    assert loan.status == "active"
    assert loan.disbursed_at == disbursement.disbursed_at


def test_duplicate_disbursement_is_rejected(
    session, approved_loan, active_loan
):
    arguments = {
        "loan_id": approved_loan,
        "amount": Decimal("10000.00"),
        "disbursed_at": datetime(
            2026, 11, 29, 10, 0, tzinfo=timezone.utc
        ),
        "recorded_by_user_id": active_loan["owner_user_id"],
    }

    record_disbursement(**arguments)

    with pytest.raises(ValueError, match="Only approved loans"):
        record_disbursement(**arguments)

    assert (
        session.query(Disbursement)
        .filter_by(loan_id=approved_loan)
        .count()
        == 1
    )


def test_wrong_disbursement_amount_is_rejected(
    session, approved_loan, active_loan
):
    with pytest.raises(
        ValueError,
        match="must equal the approved loan principal",
    ):
        record_disbursement(
            loan_id=approved_loan,
            amount=Decimal("9000.00"),
            disbursed_at=datetime(
                2026, 11, 29, 10, 0, tzinfo=timezone.utc
            ),
            recorded_by_user_id=active_loan["owner_user_id"],
        )

    session.expire_all()
    loan = session.get(Loan, approved_loan)

    assert loan.status == "approved"
    assert (
        session.query(Disbursement)
        .filter_by(loan_id=approved_loan)
        .count()
        == 0
    )


def test_other_user_cannot_disburse_loan(
    session, approved_loan, active_loan
):
    unauthorized_user = User(
        email="unauthorized-disbursement@example.com",
        role="borrower",
    )
    unauthorized_user.set_password("test-password")
    db.session.add(unauthorized_user)
    db.session.commit()

    with pytest.raises(PermissionError, match="not authorized"):
        record_disbursement(
            loan_id=approved_loan,
            amount=Decimal("10000.00"),
            disbursed_at=datetime(
                2026, 11, 29, 10, 0, tzinfo=timezone.utc
            ),
            recorded_by_user_id=unauthorized_user.id,
        )

    session.expire_all()
    loan = session.get(Loan, approved_loan)

    assert loan.status == "approved"
    assert loan.disbursed_at is None
    assert (
        session.query(Disbursement)
        .filter_by(loan_id=approved_loan)
        .count()
        == 0
    )
