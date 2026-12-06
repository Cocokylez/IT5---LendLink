
from datetime import date
from decimal import Decimal

import pytest

from app.models import Installment, Loan, User
from app.services.loan_approval_service import approve_loan


@pytest.fixture
def pending_loan(session, active_loan):
    active = session.get(Loan, active_loan["loan_id"])

    loan = Loan(
        borrower_profile_id=active.borrower_profile_id,
        lender_id=active.lender_id,
        principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
    )
    session.add(loan)
    session.commit()

    return loan.id


def test_approval_creates_repayment_schedule(
    session, pending_loan, active_loan
):
    loan = approve_loan(
        loan_id=pending_loan,
        actor_user_id=active_loan["owner_user_id"],
        approved_principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2"),
        term_months=6,
        first_due_date=date(2026, 12, 31),
    )

    installments = (
        session.query(Installment)
        .filter_by(loan_id=pending_loan)
        .order_by(Installment.installment_number)
        .all()
    )

    assert loan.status == "approved"
    assert loan.principal == Decimal("10000.00")
    assert loan.monthly_interest_rate == Decimal("2.0000")
    assert loan.term_months == 6
    assert loan.approved_at is not None

    assert len(installments) == 6
    assert installments[0].due_date == date(2026, 12, 31)
    assert installments[1].due_date == date(2027, 1, 31)
    assert installments[0].amount_due == Decimal("1866.67")
    assert sum(
        (item.amount_due for item in installments),
        Decimal("0.00"),
    ) == Decimal("11200.00")


def test_cannot_approve_same_loan_twice(
    pending_loan, active_loan
):
    approve_loan(
        loan_id=pending_loan,
        actor_user_id=active_loan["owner_user_id"],
        approved_principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2"),
        term_months=6,
        first_due_date=date(2026, 12, 31),
    )

    with pytest.raises(ValueError, match="Only pending loans"):
        approve_loan(
            loan_id=pending_loan,
            actor_user_id=active_loan["owner_user_id"],
            approved_principal=Decimal("10000.00"),
            monthly_interest_rate=Decimal("2"),
            term_months=6,
            first_due_date=date(2026, 12, 31),
        )


def test_invalid_principal_does_not_approve_loan(
    session, pending_loan, active_loan
):
    with pytest.raises(ValueError, match="Principal"):
        approve_loan(
            loan_id=pending_loan,
            actor_user_id=active_loan["owner_user_id"],
            approved_principal=0,
            monthly_interest_rate=Decimal("2"),
            term_months=6,
            first_due_date=date(2026, 12, 31),
        )

    session.expire_all()
    loan = session.get(Loan, pending_loan)

    assert loan.status == "pending"
    assert loan.approved_at is None

    assert (
        session.query(Installment)
        .filter_by(loan_id=pending_loan)
        .count()
        == 0
    )


def test_other_user_cannot_approve_loan(
    session, pending_loan, active_loan
):
    other_user = User(
        email="unauthorized-approval@example.com",
        password_hash="test-hash",
        role="borrower",
    )
    session.add(other_user)
    session.commit()

    with pytest.raises(PermissionError, match="not authorized"):
        approve_loan(
            loan_id=pending_loan,
            actor_user_id=other_user.id,
            approved_principal=Decimal("10000.00"),
            monthly_interest_rate=Decimal("2"),
            term_months=6,
            first_due_date=date(2026, 12, 31),
        )

    session.expire_all()
    loan = session.get(Loan, pending_loan)

    assert loan.status == "pending"
    assert loan.approved_at is None
    assert (
        session.query(Installment)
        .filter_by(loan_id=pending_loan)
        .count()
        == 0
    )
