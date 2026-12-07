from decimal import Decimal
from hashlib import sha256
from secrets import token_urlsafe

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Loan, User, BorrowerProfile
from app.services.loan_application_service import (
    submit_loan_application,
    DuplicateLoanApplicationError,
)
from app.services.loan_offering_service import (
    create_loan_offering,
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
        name="Idempotency Test Offering",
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
        "lender_id": existing_loan.lender_id,
    }


def submit_application(data, nonce=None):
    return submit_loan_application(
        actor_user_id=data["borrower_user_id"],
        offering_id=data["offering_id"],
        requested_amount=Decimal("10000.00"),
        term_months=6,
        submission_nonce=nonce,
    )


def test_submission_key_is_generated_and_stored(
    session, application_data
):
    nonce = token_urlsafe(32)

    loan = submit_application(application_data, nonce)
    loan_id = loan.id

    expected_key = sha256(
        (
            f"{application_data['borrower_profile_id']}"
            f":{nonce}"
        ).encode("utf-8")
    ).hexdigest()

    session.expire_all()

    stored_loan = session.get(Loan, loan_id)

    assert stored_loan.application_submission_key == expected_key
    assert len(stored_loan.application_submission_key) == 64
    assert stored_loan.status == "pending"


def test_same_nonce_cannot_create_duplicate_application(
    session, application_data
):
    nonce = token_urlsafe(32)
    original_count = session.query(Loan).count()

    first_loan = submit_application(application_data, nonce)
    first_loan_id = first_loan.id

    with pytest.raises(
        DuplicateLoanApplicationError,
        match="already been submitted",
    ):
        submit_application(application_data, nonce)

    assert session.query(Loan).count() == original_count + 1
    assert session.get(Loan, first_loan_id) is not None


def test_different_nonces_allow_separate_applications(
    session, application_data
):
    original_count = session.query(Loan).count()

    first_loan = submit_application(
        application_data, token_urlsafe(32)
    )

    second_loan = submit_application(
        application_data, token_urlsafe(32)
    )

    assert first_loan.id != second_loan.id

    assert (
        first_loan.application_submission_key
        != second_loan.application_submission_key
    )

    assert session.query(Loan).count() == original_count + 2


def test_same_nonce_is_isolated_between_borrowers(
    session, application_data
):
    second_user = User(
        email="second-borrower@example.com",
        role=User.ROLE_BORROWER,
    )
    second_user.set_password("test-password")

    session.add(second_user)
    session.flush()

    second_profile = BorrowerProfile(
        user_id=second_user.id,
        first_name="Second",
        last_name="Borrower",
    )

    session.add(second_profile)
    session.commit()

    second_data = {
        **application_data,
        "borrower_user_id": second_user.id,
        "borrower_profile_id": second_profile.id,
    }

    nonce = token_urlsafe(32)

    first_loan = submit_application(
        application_data, nonce
    )

    second_loan = submit_application(
        second_data, nonce
    )

    assert first_loan.id != second_loan.id

    assert (
        first_loan.borrower_profile_id
        != second_loan.borrower_profile_id
    )

    assert (
        first_loan.application_submission_key
        != second_loan.application_submission_key
    )


@pytest.mark.parametrize(
    "nonce",
    [
        "",
        "   ",
        "x" * 129,
        12345,
    ],
)
def test_invalid_nonce_does_not_create_loan(
    session, application_data, nonce
):
    original_count = session.query(Loan).count()

    with pytest.raises(
        ValueError,
        match="Invalid application submission identifier",
    ):
        submit_application(application_data, nonce)

    assert session.query(Loan).count() == original_count


def test_missing_nonce_preserves_backward_compatibility(
    session, application_data
):
    original_count = session.query(Loan).count()

    first_loan = submit_application(application_data)
    second_loan = submit_application(application_data)

    assert first_loan.id != second_loan.id
    assert first_loan.application_submission_key is None
    assert second_loan.application_submission_key is None

    assert session.query(Loan).count() == original_count + 2


def test_database_rejects_duplicate_submission_key(
    session, application_data
):
    first_loan = submit_application(
        application_data, token_urlsafe(32)
    )

    submission_key = first_loan.application_submission_key
    original_count = session.query(Loan).count()

    duplicate = Loan(
        borrower_profile_id=application_data[
            "borrower_profile_id"
        ],
        lender_id=application_data["lender_id"],
        loan_offering_id=application_data["offering_id"],
        principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
        application_submission_key=submission_key,
    )

    session.add(duplicate)

    with pytest.raises(IntegrityError):
        session.commit()

    session.rollback()

    assert session.query(Loan).count() == original_count

    assert session.query(Loan).filter_by(
        application_submission_key=submission_key
    ).count() == 1


def test_session_remains_usable_after_duplicate_rejection(
    session, application_data
):
    nonce = token_urlsafe(32)
    original_count = session.query(Loan).count()

    first_loan = submit_application(application_data, nonce)

    with pytest.raises(DuplicateLoanApplicationError):
        submit_application(application_data, nonce)

    second_loan = submit_application(
        application_data, token_urlsafe(32)
    )

    assert first_loan.id != second_loan.id
    assert session.query(Loan).count() == original_count + 2

def test_service_recovers_from_database_submission_collision(
    session, application_data, monkeypatch
):
    from app.services import loan_application_service as service

    nonce = token_urlsafe(32)

    first_loan = submit_application(application_data, nonce)
    first_loan_id = first_loan.id

    original_count = session.query(Loan).count()
    original_scalar = service.db.session.scalar

    lookup_count = 0

    def simulate_stale_lookup(*args, **kwargs):
        nonlocal lookup_count

        lookup_count += 1

        if lookup_count == 1:
            return None

        return original_scalar(*args, **kwargs)

    monkeypatch.setattr(
        service.db.session,
        "scalar",
        simulate_stale_lookup,
    )

    with pytest.raises(
        DuplicateLoanApplicationError,
        match="already been submitted",
    ) as error:
        submit_application(application_data, nonce)

    assert isinstance(error.value.__cause__, IntegrityError)

    assert session.query(Loan).count() == original_count
    assert session.get(Loan, first_loan_id) is not None


def test_unrelated_integrity_error_is_not_treated_as_duplicate(
    session, application_data, monkeypatch
):
    import sqlite3

    from app.services import loan_application_service as service

    nonce = token_urlsafe(32)

    submit_application(application_data, nonce)

    original_count = session.query(Loan).count()
    original_scalar = service.db.session.scalar

    lookup_count = 0

    def simulate_stale_lookup(*args, **kwargs):
        nonlocal lookup_count

        lookup_count += 1

        if lookup_count == 1:
            return None

        return original_scalar(*args, **kwargs)

    unrelated_error = IntegrityError(
        "INSERT INTO loans",
        {},
        sqlite3.IntegrityError(
            "FOREIGN KEY constraint failed"
        ),
    )

    def raise_unrelated_error(*args, **kwargs):
        raise unrelated_error

    monkeypatch.setattr(
        service.db.session,
        "scalar",
        simulate_stale_lookup,
    )

    monkeypatch.setattr(
        service,
        "validate_loan_application",
        raise_unrelated_error,
    )

    with pytest.raises(IntegrityError) as error:
        submit_application(application_data, nonce)

    assert error.value is unrelated_error
    assert session.query(Loan).count() == original_count
