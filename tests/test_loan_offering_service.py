from decimal import Decimal

import pytest

from app.models import Loan, Lender, LoanOffering, User
from app.services.loan_offering_service import (
    create_loan_offering,
    update_loan_offering,
    set_loan_offering_status,
    get_available_loan_offerings,
    validate_loan_application,
)


@pytest.fixture
def offering_data(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    return {
        "lender_id": loan.lender_id,
        "actor_user_id": active_loan["owner_user_id"],
        "name": "Personal Loan",
        "description": "Test loan offering",
        "minimum_amount": Decimal("5000.00"),
        "maximum_amount": Decimal("50000.00"),
        "monthly_interest_rate": Decimal("2.0000"),
        "minimum_term_months": 3,
        "maximum_term_months": 12,
    }


@pytest.fixture
def offering(session, offering_data):
    return create_loan_offering(**offering_data)


def test_create_loan_offering(session, offering_data):
    offering = create_loan_offering(**offering_data)

    assert offering.id is not None
    assert offering.name == "Personal Loan"
    assert offering.is_active is True
    assert offering.minimum_amount == Decimal("5000.00")
    assert offering.maximum_amount == Decimal("50000.00")
    assert offering.monthly_interest_rate == Decimal("2.0000")
    assert offering.minimum_term_months == 3
    assert offering.maximum_term_months == 12


def test_unauthorized_owner_cannot_create_offering(
    session, offering_data
):
    other_owner = User(
        email="other-owner@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")

    session.add(other_owner)
    session.commit()

    offering_data["actor_user_id"] = other_owner.id

    with pytest.raises(PermissionError):
        create_loan_offering(**offering_data)

    assert session.query(LoanOffering).count() == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", ""),
        ("minimum_amount", Decimal("0")),
        ("maximum_amount", Decimal("1000.00")),
        ("monthly_interest_rate", Decimal("-1")),
        ("minimum_term_months", 0),
        ("maximum_term_months", 2),
        ("maximum_term_months", 121),
        ("minimum_amount", Decimal("5000.001")),
        ("monthly_interest_rate", Decimal("NaN")),
        ("minimum_term_months", True),
    ],
)
def test_invalid_offering_data(
    session, offering_data, field, value
):
    offering_data[field] = value

    with pytest.raises(ValueError):
        create_loan_offering(**offering_data)

    assert session.query(LoanOffering).count() == 0


def test_update_loan_offering(
    session, offering, offering_data
):
    data = offering_data.copy()
    data.pop("lender_id")

    data["name"] = "Updated Personal Loan"
    data["monthly_interest_rate"] = Decimal("3.0000")

    updated = update_loan_offering(
        offering_id=offering.id,
        **data,
    )

    assert updated.id == offering.id
    assert updated.name == "Updated Personal Loan"
    assert updated.monthly_interest_rate == Decimal("3.0000")


def test_deactivate_and_reactivate_offering(
    session, offering, offering_data
):
    offering_id = offering.id
    owner_id = offering_data["actor_user_id"]

    set_loan_offering_status(
        offering_id=offering_id,
        actor_user_id=owner_id,
        is_active=False,
    )

    assert get_available_loan_offerings() == []

    set_loan_offering_status(
        offering_id=offering_id,
        actor_user_id=owner_id,
        is_active=True,
    )

    available = get_available_loan_offerings()

    assert len(available) == 1
    assert available[0].id == offering_id


def test_pending_lender_offering_is_unavailable(
    session, offering
):
    lender = session.get(Lender, offering.lender_id)
    lender.status = "pending"
    session.commit()

    assert get_available_loan_offerings() == []


def test_available_offerings_filter_by_lender(
    session, offering
):
    available = get_available_loan_offerings(
        lender_id=offering.lender_id
    )

    assert len(available) == 1
    assert available[0].id == offering.id

    assert get_available_loan_offerings(
        lender_id=999999
    ) == []


def test_valid_loan_application_terms(session, offering):
    result = validate_loan_application(
        offering_id=offering.id,
        requested_amount=Decimal("10000.00"),
        term_months=6,
    )

    assert result.id == offering.id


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
def test_invalid_loan_application_terms(
    session, offering, amount, term
):
    with pytest.raises(ValueError):
        validate_loan_application(
            offering_id=offering.id,
            requested_amount=amount,
            term_months=term,
        )


def test_inactive_offering_rejects_application(
    session, offering, offering_data
):
    set_loan_offering_status(
        offering_id=offering.id,
        actor_user_id=offering_data["actor_user_id"],
        is_active=False,
    )

    with pytest.raises(ValueError):
        validate_loan_application(
            offering_id=offering.id,
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )


def test_pending_lender_rejects_application(
    session, offering
):
    lender = session.get(Lender, offering.lender_id)
    lender.status = "pending"
    session.commit()

    with pytest.raises(ValueError):
        validate_loan_application(
            offering_id=offering.id,
            requested_amount=Decimal("10000.00"),
            term_months=6,
        )
def test_create_offering_rejects_invalid_installments(
    session, offering_data
):
    offering_data.update({
        "minimum_amount": Decimal("1.00"),
        "maximum_amount": Decimal("1000.00"),
        "monthly_interest_rate": Decimal("0"),
        "minimum_term_months": 120,
        "maximum_term_months": 120,
    })

    with pytest.raises(
        ValueError,
        match="zero or negative installment",
    ):
        create_loan_offering(**offering_data)

    assert session.query(LoanOffering).count() == 0


def test_update_offering_rejects_invalid_installments(
    session, offering, offering_data
):
    offering_id = offering.id

    data = offering_data.copy()
    data.pop("lender_id")

    data.update({
        "minimum_amount": Decimal("1.00"),
        "maximum_amount": Decimal("1000.00"),
        "monthly_interest_rate": Decimal("0"),
        "minimum_term_months": 120,
        "maximum_term_months": 120,
    })

    with pytest.raises(
        ValueError,
        match="zero or negative installment",
    ):
        update_loan_offering(
            offering_id=offering_id,
            **data,
        )

    unchanged = session.get(LoanOffering, offering_id)

    assert unchanged.minimum_amount == Decimal("5000.00")
    assert unchanged.maximum_amount == Decimal("50000.00")
    assert unchanged.monthly_interest_rate == Decimal("2.0000")
    assert unchanged.minimum_term_months == 3
    assert unchanged.maximum_term_months == 12


def test_unauthorized_owner_cannot_update_offering(
    session, offering, offering_data
):
    offering_id = offering.id

    other_owner = User(
        email="unauthorized-update@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")

    session.add(other_owner)
    session.commit()

    data = offering_data.copy()
    data.pop("lender_id")

    data["actor_user_id"] = other_owner.id
    data["name"] = "Unauthorized Update"

    with pytest.raises(PermissionError):
        update_loan_offering(
            offering_id=offering_id,
            **data,
        )

    unchanged = session.get(LoanOffering, offering_id)

    assert unchanged.name == "Personal Loan"


def test_unauthorized_owner_cannot_change_offering_status(
    session, offering
):
    offering_id = offering.id

    other_owner = User(
        email="unauthorized-status@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")

    session.add(other_owner)
    session.commit()

    with pytest.raises(PermissionError):
        set_loan_offering_status(
            offering_id=offering_id,
            actor_user_id=other_owner.id,
            is_active=False,
        )

    unchanged = session.get(LoanOffering, offering_id)

    assert unchanged.is_active is True
