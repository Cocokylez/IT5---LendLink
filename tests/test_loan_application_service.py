from decimal import Decimal

import pytest

from app.models import Loan, User, Lender, BorrowerProfile
from app.services.loan_offering_service import (
    create_loan_offering,
    update_loan_offering,
    set_loan_offering_status,
)
from app.services.loan_application_service import (
    submit_loan_application,
)


@pytest.fixture
def application_data(session, active_loan):
    existing_loan = session.get(
        Loan, active_loan["loan_id"]
    )

    borrower = session.get(
        BorrowerProfile,
        existing_loan.borrower_profile_id,
    )

    offering = create_loan_offering(
        lender_id=existing_loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        name="Personal Loan",
        description="Test offering",
        minimum_amount=Decimal("5000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        minimum_term_months=3,
        maximum_term_months=12,
    )

    return {
        "offering_id": offering.id,
        "borrower_user_id": borrower.user_id,
        "borrower_profile_id": borrower.id,
        "owner_user_id": active_loan["owner_user_id"],
        "lender_id": existing_loan.lender_id,
    }


def test_submit_loan_application(session, application_data):
    loan = submit_loan_application(
        actor_user_id=application_data["borrower_user_id"],
        offering_id=application_data["offering_id"],
        requested_amount=Decimal("10000.00"),
        term_months=6,
    )

    assert loan.id is not None
    assert loan.status == "pending"
    assert loan.principal == Decimal("10000.00")
    assert loan.monthly_interest_rate == Decimal("2.0000")
    assert loan.term_months == 6

    assert loan.borrower_profile_id == (
        application_data["borrower_profile_id"]
    )
    assert loan.lender_id == application_data["lender_id"]
    assert loan.loan_offering_id == application_data["offering_id"]

    assert len(loan.installments) == 0
    assert loan.disbursement is None


def test_owner_cannot_submit_application(
    session, application_data
):
    with pytest.raises(PermissionError):
        submit_loan_application(
            actor_user_id=application_data["owner_user_id"],
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_inactive_borrower_cannot_apply(
    session, application_data
):
    user = session.get(
        User, application_data["borrower_user_id"]
    )
    user.is_active = False
    session.commit()

    with pytest.raises(PermissionError):
        submit_loan_application(
            actor_user_id=user.id,
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_nonexistent_user_cannot_apply(
    session, application_data
):
    with pytest.raises(PermissionError):
        submit_loan_application(
            actor_user_id=999999,
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_borrower_without_profile_cannot_apply(
    session, application_data
):
    user = User(
        email="no-profile@example.com",
        role=User.ROLE_BORROWER,
    )
    user.set_password("test-password")

    session.add(user)
    session.commit()

    with pytest.raises(
        ValueError, match="Borrower profile not found"
    ):
        submit_loan_application(
            actor_user_id=user.id,
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


@pytest.mark.parametrize(
    "amount,term",
    [
        (Decimal("4999.99"), 6),
        (Decimal("50000.01"), 6),
        (Decimal("10000.00"), 2),
        (Decimal("10000.00"), 13),
        (Decimal("10000.001"), 6),
        (Decimal("10000.00"), 121),
    ],
)
def test_invalid_application_does_not_create_loan(
    session, application_data, amount, term
):
    original_count = session.query(Loan).count()

    with pytest.raises(ValueError):
        submit_loan_application(
            actor_user_id=application_data["borrower_user_id"],
            offering_id=application_data["offering_id"],
            requested_amount=amount,
            term_months=term,
        )

    assert session.query(Loan).count() == original_count


def test_inactive_offering_cannot_receive_application(
    session, application_data
):
    set_loan_offering_status(
        offering_id=application_data["offering_id"],
        actor_user_id=application_data["owner_user_id"],
        is_active=False,
    )

    with pytest.raises(ValueError):
        submit_loan_application(
            actor_user_id=application_data["borrower_user_id"],
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_pending_lender_cannot_receive_application(
    session, application_data
):
    lender = session.get(
        Lender, application_data["lender_id"]
    )
    lender.status = "pending"
    session.commit()

    with pytest.raises(ValueError):
        submit_loan_application(
            actor_user_id=application_data["borrower_user_id"],
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_offering_update_preserves_existing_loan_terms(
    session, application_data
):
    loan = submit_loan_application(
        actor_user_id=application_data["borrower_user_id"],
        offering_id=application_data["offering_id"],
        requested_amount=Decimal("10000.00"),
        term_months=6,
    )

    loan_id = loan.id

    update_loan_offering(
        offering_id=application_data["offering_id"],
        actor_user_id=application_data["owner_user_id"],
        name="Updated Personal Loan",
        description="Updated offering",
        minimum_amount=Decimal("5000.00"),
        maximum_amount=Decimal("50000.00"),
        monthly_interest_rate=Decimal("3.0000"),
        minimum_term_months=3,
        maximum_term_months=12,
    )

    existing_loan = session.get(Loan, loan_id)

    assert existing_loan.monthly_interest_rate == Decimal("2.0000")
    assert existing_loan.principal == Decimal("10000.00")
    assert existing_loan.term_months == 6

    new_loan = submit_loan_application(
        actor_user_id=application_data["borrower_user_id"],
        offering_id=application_data["offering_id"],
        requested_amount=Decimal("10000.00"),
        term_months=6,
    )

    assert new_loan.monthly_interest_rate == Decimal("3.0000")


def test_borrower_with_active_loan_can_apply(
    session, application_data
):
    active_count = session.query(Loan).filter_by(
        borrower_profile_id=application_data["borrower_profile_id"],
        status="active",
    ).count()

    assert active_count >= 1

    loan = submit_loan_application(
        actor_user_id=application_data["borrower_user_id"],
        offering_id=application_data["offering_id"],
        requested_amount=Decimal("10000.00"),
        term_months=6,
    )

    assert loan.status == "pending"

def test_financially_invalid_application_does_not_create_loan(
    session, application_data
):
    update_loan_offering(
        offering_id=application_data["offering_id"],
        actor_user_id=application_data["owner_user_id"],
        name="Financial Boundary Test",
        description="Test intermediate loan amounts",
        minimum_amount=Decimal("1.20"),
        maximum_amount=Decimal("2.40"),
        monthly_interest_rate=Decimal("0"),
        minimum_term_months=120,
        maximum_term_months=120,
    )

    original_count = session.query(Loan).count()

    with pytest.raises(
        ValueError,
        match="zero or negative installment",
    ):
        submit_loan_application(
            actor_user_id=application_data["borrower_user_id"],
            offering_id=application_data["offering_id"],
            requested_amount=Decimal("1.80"),
            term_months=120,
        )

    assert session.query(Loan).count() == original_count
