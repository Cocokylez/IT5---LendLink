
import re
from decimal import Decimal

import pytest
from flask import g, has_app_context

from app.models import Lender, Loan, LoanOffering, User
from app.services.loan_offering_service import (
    create_loan_offering,
    get_available_loan_offerings,
)


def signed_in(app, user_id):
    if has_app_context():
        g.pop("_login_user", None)

    client = app.test_client()

    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True

    return client


def form_token(client, path):
    response = client.get(path)
    assert response.status_code == 200

    token = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"',
        response.text,
    )

    assert token is not None

    return token.group(1)


def valid_form_data():
    return {
        "name": "Personal Loan",
        "description": "Test loan offering",
        "minimum_amount": "5000.00",
        "maximum_amount": "50000.00",
        "monthly_interest_rate": "2.0000",
        "minimum_term_months": "3",
        "maximum_term_months": "12",
    }


@pytest.fixture
def lender_id(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])
    return loan.lender_id


@pytest.fixture
def offering(session, active_loan, lender_id):
    data = valid_form_data()

    data["minimum_term_months"] = 3
    data["maximum_term_months"] = 12

    return create_loan_offering(
        lender_id=lender_id,
        actor_user_id=active_loan["owner_user_id"],
        **data,
    )


@pytest.fixture
def other_offering(session):
    owner = User(
        email="other-offering-owner@example.com",
        role=User.ROLE_OWNER,
    )
    owner.set_password("test-password")

    session.add(owner)
    session.flush()

    lender = Lender(
        name="Restricted Lender",
        status="approved",
        owner_user_id=owner.id,
    )

    session.add(lender)
    session.commit()

    return create_loan_offering(
        lender_id=lender.id,
        actor_user_id=owner.id,
        name="Restricted Business Loan",
        description="Another owner's offering",
        minimum_amount="10000.00",
        maximum_amount="100000.00",
        monthly_interest_rate="3.0000",
        minimum_term_months=6,
        maximum_term_months=18,
    )


def test_dashboard_has_offering_management_link(
    app, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get("/owner/")

    assert response.status_code == 200
    assert "Manage loan offerings" in response.text
    assert (
        f"/owner/lenders/{lender_id}/offerings"
        in response.text
    )


def test_owner_can_view_offerings(
    app, active_loan, lender_id, offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/lenders/{lender_id}/offerings"
    )

    assert response.status_code == 200
    assert "Personal Loan" in response.text
    assert "5,000.00" in response.text
    assert "50,000.00" in response.text
    assert "Active" in response.text


def test_empty_offering_list(
    app, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/lenders/{lender_id}/offerings"
    )

    assert response.status_code == 200
    assert "No loan offerings yet" in response.text


def test_owner_can_open_create_form(
    app, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/lenders/{lender_id}/offerings/create"
    )

    assert response.status_code == 200
    assert "Create loan offering" in response.text
    assert 'name="minimum_amount"' in response.text
    assert 'name="monthly_interest_rate"' in response.text
    assert 'name="csrf_token"' in response.text


def test_owner_can_create_offering(
    app, session, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/lenders/{lender_id}/offerings/create"

    data = valid_form_data()
    data["csrf_token"] = form_token(client, path)

    response = client.post(path, data=data)

    assert response.status_code == 302

    created = session.query(LoanOffering).one()

    assert created.lender_id == lender_id
    assert created.name == "Personal Loan"
    assert created.minimum_amount == Decimal("5000.00")
    assert created.maximum_amount == Decimal("50000.00")
    assert created.monthly_interest_rate == Decimal("2.0000")
    assert created.minimum_term_months == 3
    assert created.maximum_term_months == 12
    assert created.is_active is True


def test_owner_can_open_edit_form(
    app, active_loan, offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/offerings/{offering.id}/edit"
    )

    assert response.status_code == 200
    assert "Edit loan offering" in response.text
    assert 'value="Personal Loan"' in response.text
    assert 'value="5000.00"' in response.text


def test_owner_can_update_offering(
    app, session, active_loan, offering
):
    offering_id = offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/offerings/{offering_id}/edit"

    data = valid_form_data()
    data.update({
        "name": "Updated Personal Loan",
        "maximum_amount": "75000.00",
        "monthly_interest_rate": "3.0000",
        "maximum_term_months": "18",
        "csrf_token": form_token(client, path),
    })

    response = client.post(path, data=data)

    assert response.status_code == 302

    session.expire_all()

    updated = session.get(LoanOffering, offering_id)

    assert updated.name == "Updated Personal Loan"
    assert updated.maximum_amount == Decimal("75000.00")
    assert updated.monthly_interest_rate == Decimal("3.0000")
    assert updated.maximum_term_months == 18
    assert session.query(LoanOffering).count() == 1


def test_owner_can_deactivate_offering(
    app, session, active_loan, offering
):
    offering_id = offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    list_path = (
        f"/owner/lenders/{offering.lender_id}/offerings"
    )

    token = form_token(client, list_path)

    response = client.post(
        f"/owner/offerings/{offering_id}/deactivate",
        data={"csrf_token": token},
    )

    assert response.status_code == 302

    session.expire_all()

    assert session.get(
        LoanOffering, offering_id
    ).is_active is False

    assert get_available_loan_offerings() == []

    page = client.get(list_path)

    assert page.status_code == 200
    assert "Inactive" in page.text


def test_owner_can_reactivate_offering(
    app, session, active_loan, offering
):
    offering_id = offering.id

    offering.is_active = False
    session.commit()

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    list_path = (
        f"/owner/lenders/{offering.lender_id}/offerings"
    )

    token = form_token(client, list_path)

    response = client.post(
        f"/owner/offerings/{offering_id}/activate",
        data={"csrf_token": token},
    )

    assert response.status_code == 302

    session.expire_all()

    assert session.get(
        LoanOffering, offering_id
    ).is_active is True

    available = get_available_loan_offerings()

    assert len(available) == 1
    assert available[0].id == offering_id


@pytest.mark.parametrize(
    "field,value",
    [
        ("name", ""),
        ("name", "   "),
        ("name", "A" * 151),
        ("minimum_amount", ""),
        ("minimum_amount", "invalid"),
        ("minimum_amount", "0"),
        ("minimum_amount", "-100"),
        ("minimum_amount", "5000.001"),
        ("minimum_amount", "NaN"),
        ("minimum_amount", "Infinity"),
        ("maximum_amount", "1000.00"),
        ("maximum_amount", "10000000000.00"),
        ("monthly_interest_rate", "-1"),
        ("monthly_interest_rate", "2.00001"),
        ("monthly_interest_rate", "1000"),
        ("monthly_interest_rate", "NaN"),
        ("monthly_interest_rate", "Infinity"),
        ("minimum_term_months", "0"),
        ("minimum_term_months", "3.5"),
        ("maximum_term_months", "2"),
        ("maximum_term_months", "121"),
    ],
)
def test_invalid_offering_form_is_rejected(
    app, session, active_loan, lender_id, field, value
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/lenders/{lender_id}/offerings/create"

    data = valid_form_data()
    data[field] = value
    data["csrf_token"] = form_token(client, path)

    response = client.post(path, data=data)

    assert response.status_code == 400
    assert session.query(LoanOffering).count() == 0


def test_backend_rejects_invalid_installment_calculation(
    app, session, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/lenders/{lender_id}/offerings/create"

    data = valid_form_data()
    data.update({
        "minimum_amount": "1.00",
        "maximum_amount": "1000.00",
        "monthly_interest_rate": "0",
        "minimum_term_months": "120",
        "maximum_term_months": "120",
        "csrf_token": form_token(client, path),
    })

    response = client.post(path, data=data)

    assert response.status_code == 400
    assert session.query(LoanOffering).count() == 0


def test_invalid_edit_preserves_existing_offering(
    app, session, active_loan, offering
):
    offering_id = offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/offerings/{offering_id}/edit"

    data = valid_form_data()
    data.update({
        "name": "Invalid Update",
        "maximum_amount": "1000.00",
        "csrf_token": form_token(client, path),
    })

    response = client.post(path, data=data)

    assert response.status_code == 400

    session.expire_all()

    unchanged = session.get(LoanOffering, offering_id)

    assert unchanged.name == "Personal Loan"
    assert unchanged.maximum_amount == Decimal("50000.00")


def test_anonymous_cannot_access_offerings(
    app, lender_id
):
    client = app.test_client()

    response = client.get(
        f"/owner/lenders/{lender_id}/offerings"
    )

    assert response.status_code == 302


def test_borrower_cannot_access_offering_pages(
    app, session, offering
):
    borrower = session.query(User).filter_by(
        email="borrower@example.com"
    ).one()

    client = signed_in(app, borrower.id)

    paths = [
        f"/owner/lenders/{offering.lender_id}/offerings",
        f"/owner/lenders/{offering.lender_id}/offerings/create",
        f"/owner/offerings/{offering.id}/edit",
    ]

    for path in paths:
        assert client.get(path).status_code == 403


def test_owner_cannot_access_other_owners_offerings(
    app, active_loan, other_offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    paths = [
        f"/owner/lenders/{other_offering.lender_id}/offerings",
        f"/owner/lenders/{other_offering.lender_id}/offerings/create",
        f"/owner/offerings/{other_offering.id}/edit",
    ]

    for path in paths:
        assert client.get(path).status_code == 404


def test_offering_list_isolates_lender_data(
    app, active_loan, offering, other_offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/lenders/{offering.lender_id}/offerings"
    )

    assert response.status_code == 200
    assert "Personal Loan" in response.text
    assert "Restricted Business Loan" not in response.text


def test_owner_cannot_create_for_another_lender(
    app, session, active_loan, lender_id, other_offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    own_path = (
        f"/owner/lenders/{lender_id}/offerings/create"
    )

    data = valid_form_data()
    data["csrf_token"] = form_token(client, own_path)

    response = client.post(
        f"/owner/lenders/{other_offering.lender_id}/offerings/create",
        data=data,
    )

    assert response.status_code == 404
    assert session.query(LoanOffering).count() == 1


def test_owner_cannot_edit_another_owners_offering(
    app, session, active_loan, offering, other_offering
):
    other_id = other_offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    data = valid_form_data()
    data["name"] = "Unauthorized Update"
    data["csrf_token"] = form_token(
        client,
        f"/owner/offerings/{offering.id}/edit",
    )

    response = client.post(
        f"/owner/offerings/{other_id}/edit",
        data=data,
    )

    assert response.status_code == 404

    session.expire_all()

    assert session.get(
        LoanOffering, other_id
    ).name == "Restricted Business Loan"


def test_owner_cannot_deactivate_another_owners_offering(
    app, session, active_loan, offering, other_offering
):
    other_id = other_offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    token = form_token(
        client,
        f"/owner/lenders/{offering.lender_id}/offerings",
    )

    response = client.post(
        f"/owner/offerings/{other_id}/deactivate",
        data={"csrf_token": token},
    )

    assert response.status_code == 404

    session.expire_all()

    assert session.get(
        LoanOffering, other_id
    ).is_active is True


def test_create_offering_requires_csrf(
    app, session, active_loan, lender_id
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.post(
        f"/owner/lenders/{lender_id}/offerings/create",
        data=valid_form_data(),
    )

    assert response.status_code == 400
    assert session.query(LoanOffering).count() == 0


def test_edit_offering_requires_csrf(
    app, session, active_loan, offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    data = valid_form_data()
    data["name"] = "Unauthorized Update"

    response = client.post(
        f"/owner/offerings/{offering.id}/edit",
        data=data,
    )

    assert response.status_code == 400

    session.expire_all()

    assert offering.name == "Personal Loan"


def test_status_change_requires_csrf(
    app, session, active_loan, offering
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.post(
        f"/owner/offerings/{offering.id}/deactivate"
    )

    assert response.status_code == 400

    session.expire_all()

    assert offering.is_active is True


@pytest.mark.parametrize(
    "action", ["activate", "deactivate"]
)
def test_status_change_does_not_allow_get(
    app, active_loan, offering, action
):
    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/offerings/{offering.id}/{action}"
    )

    assert response.status_code == 405


def test_pending_lender_can_manage_offerings(
    app, session, active_loan, offering
):
    lender = session.get(Lender, offering.lender_id)
    lender.status = "pending"
    session.commit()

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    response = client.get(
        f"/owner/lenders/{lender.id}/offerings"
    )

    assert response.status_code == 200
    assert "Personal Loan" in response.text
    assert "not yet approved" in response.text
    assert get_available_loan_offerings() == []


def test_offering_update_preserves_existing_loan_terms(
    app, session, active_loan, offering
):
    original_loan = session.get(
        Loan, active_loan["loan_id"]
    )

    existing_loan = Loan(
        borrower_profile_id=original_loan.borrower_profile_id,
        lender_id=offering.lender_id,
        loan_offering_id=offering.id,
        principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
    )

    session.add(existing_loan)
    session.commit()

    loan_id = existing_loan.id
    offering_id = offering.id

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    path = f"/owner/offerings/{offering_id}/edit"

    data = valid_form_data()
    data.update({
        "monthly_interest_rate": "4.0000",
        "minimum_amount": "15000.00",
        "minimum_term_months": "9",
        "csrf_token": form_token(client, path),
    })

    response = client.post(path, data=data)

    assert response.status_code == 302

    session.expire_all()

    unchanged = session.get(Loan, loan_id)
    updated = session.get(LoanOffering, offering_id)

    assert updated.monthly_interest_rate == Decimal("4.0000")
    assert updated.minimum_amount == Decimal("15000.00")
    assert updated.minimum_term_months == 9

    assert unchanged.loan_offering_id == offering_id
    assert unchanged.principal == Decimal("10000.00")
    assert unchanged.monthly_interest_rate == Decimal("2.0000")
    assert unchanged.term_months == 6
    assert unchanged.status == "pending"


@pytest.mark.parametrize(
    "action",
    ["create", "edit", "activate", "deactivate"],
)
def test_borrower_cannot_modify_offerings(
    app, session, offering, action
):
    borrower = session.query(User).filter_by(
        email="borrower@example.com"
    ).one()

    client = signed_in(app, borrower.id)

    token = form_token(client, "/")

    data = valid_form_data()
    data["name"] = "Unauthorized Borrower Update"
    data["csrf_token"] = token

    if action == "create":
        path = (
            f"/owner/lenders/{offering.lender_id}"
            "/offerings/create"
        )
    else:
        path = f"/owner/offerings/{offering.id}/{action}"

    response = client.post(path, data=data)

    assert response.status_code == 403

    session.expire_all()

    assert session.query(LoanOffering).count() == 1
    assert offering.name == "Personal Loan"
    assert offering.is_active is True


def test_owner_cannot_activate_another_owners_offering(
    app, session, active_loan, offering, other_offering
):
    other_id = other_offering.id

    other_offering.is_active = False
    session.commit()

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    token = form_token(
        client,
        f"/owner/lenders/{offering.lender_id}/offerings",
    )

    response = client.post(
        f"/owner/offerings/{other_id}/activate",
        data={"csrf_token": token},
    )

    assert response.status_code == 404

    session.expire_all()

    unchanged = session.get(LoanOffering, other_id)

    assert unchanged.is_active is False


def test_offering_changes_preserve_repayment_schedule(
    app, session, active_loan, offering
):
    loan = session.get(
        Loan, active_loan["loan_id"]
    )

    loan.loan_offering_id = offering.id
    session.commit()

    loan_id = loan.id
    offering_id = offering.id

    def schedule_snapshot(loan):
        return sorted(
            (
                item.id,
                item.installment_number,
                item.due_date,
                item.amount_due,
                item.amount_paid,
                item.status,
            )
            for item in loan.installments
        )

    original_schedule = schedule_snapshot(loan)

    original_terms = (
        loan.principal,
        loan.monthly_interest_rate,
        loan.term_months,
        loan.status,
    )

    assert len(original_schedule) == 3

    client = signed_in(
        app, active_loan["owner_user_id"]
    )

    edit_path = f"/owner/offerings/{offering_id}/edit"

    data = valid_form_data()
    data.update({
        "monthly_interest_rate": "5.0000",
        "maximum_term_months": "24",
        "csrf_token": form_token(client, edit_path),
    })

    response = client.post(edit_path, data=data)

    assert response.status_code == 302

    list_path = (
        f"/owner/lenders/{offering.lender_id}/offerings"
    )

    for action in ("deactivate", "activate"):
        response = client.post(
            f"/owner/offerings/{offering_id}/{action}",
            data={
                "csrf_token": form_token(client, list_path)
            },
        )

        assert response.status_code == 302

        session.expire_all()

        unchanged = session.get(Loan, loan_id)

        assert schedule_snapshot(unchanged) == original_schedule

        assert (
            unchanged.principal,
            unchanged.monthly_interest_rate,
            unchanged.term_months,
            unchanged.status,
        ) == original_terms

        assert unchanged.loan_offering_id == offering_id

    updated = session.get(LoanOffering, offering_id)

    assert updated.monthly_interest_rate == Decimal("5.0000")
    assert updated.maximum_term_months == 24
    assert updated.is_active is True
