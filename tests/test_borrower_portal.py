
from datetime import datetime, timedelta, timezone
from flask import template_rendered

from urllib.parse import urlsplit
from decimal import Decimal

from app.models import User, BorrowerProfile, Loan, Installment


def login_as(client, user_id):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(user_id)
        flask_session["_fresh"] = True


def test_guest_cannot_access_borrower_dashboard(app):
    client = app.test_client()

    response = client.get("/borrower/")

    assert response.status_code == 302
    assert urlsplit(response.location).path == "/login"


def test_active_borrower_can_access_dashboard(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile,
        loan.borrower_profile_id,
    )

    client = app.test_client()
    login_as(client, borrower.user_id)

    response = client.get("/borrower/")

    assert response.status_code == 200
    assert b"Borrower Dashboard" in response.data
    assert b"Test Borrower" in response.data


def test_owner_cannot_access_borrower_dashboard(
    app, active_loan
):
    client = app.test_client()
    login_as(client, active_loan["owner_user_id"])

    response = client.get("/borrower/")

    assert response.status_code == 403


def test_inactive_borrower_cannot_access_dashboard(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile,
        loan.borrower_profile_id,
    )

    user = session.get(User, borrower.user_id)
    user.is_active = False
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")

    assert response.status_code in (302, 403)


def test_borrower_without_profile_cannot_access_dashboard(
    app, session
):
    user = User(
        email="no-profile@example.com",
        role=User.ROLE_BORROWER,
    )
    user.set_password("test-password")

    session.add(user)
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")

    assert response.status_code == 403





def test_dashboard_displays_borrower_profile(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    borrower.phone = "09123456789"
    borrower.address = "Test Address"
    session.commit()

    client = app.test_client()
    login_as(client, borrower.user_id)

    response = client.get("/borrower/")

    assert response.status_code == 200
    assert b"My Profile" in response.data
    assert b"Test Borrower" in response.data
    assert b"borrower@example.com" in response.data
    assert b"09123456789" in response.data
    assert b"Test Address" in response.data



def test_dashboard_financial_summary(
    app, session, active_loan, pending_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    borrower = session.get(
        BorrowerProfile, loan.borrower_profile_id
    )

    today = datetime.now(
        timezone(timedelta(hours=8))
    ).date()

    for installment_id in active_loan["installment_ids"]:
        installment = session.get(
            Installment, installment_id
        )
        installment.due_date = today - timedelta(days=1)

    installment = session.get(
        Installment, active_loan["installment_ids"][0]
    )

    installment.amount_paid = Decimal("250.00")
    session.commit()

    captured = []

    def record_template(sender, template, context, **extra):
        captured.append(context)

    client = app.test_client()
    login_as(client, borrower.user_id)

    with template_rendered.connected_to(record_template, app):
        response = client.get("/borrower/")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert len(captured) == 1

    context = captured[0]

    assert context["active_loan_count"] == 1
    assert context["pending_count"] == 1
    assert context["overdue_installment_count"] == 3
    assert context["outstanding_balance"] == Decimal("2750.00")

    assert "Financial Overview" in html
    assert "Active Loans" in html
    assert "Pending Applications" in html
    assert "Outstanding Balance" in html
    assert "Overdue Installments" in html
    assert "₱2,750.00" in html
    assert "Borrower has an existing active loan." in html



def test_dashboard_empty_state(app, session):
    user = User(
        email="empty-borrower@example.com",
        role=User.ROLE_BORROWER,
    )
    user.set_password("test-password")

    session.add(user)
    session.flush()

    profile = BorrowerProfile(
        user_id=user.id,
        first_name="New",
        last_name="Borrower",
    )

    session.add(profile)
    session.commit()

    client = app.test_client()
    login_as(client, user.id)

    response = client.get("/borrower/")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "New Borrower" in html
    assert "Not provided" in html
    assert "₱0.00" in html
    assert (
        "No active loan or overdue installment warnings."
        in html
    )


def test_dashboard_isolates_borrower_data(
    app, session, active_loan, pending_loan
):
    other_user = User(
        email="other-borrower@example.com",
        role=User.ROLE_BORROWER,
    )
    other_user.set_password("test-password")

    session.add(other_user)
    session.flush()

    other_profile = BorrowerProfile(
        user_id=other_user.id,
        first_name="Other",
        last_name="Borrower",
    )

    session.add(other_profile)
    session.commit()

    captured = []

    def record_template(sender, template, context, **extra):
        captured.append(context)

    client = app.test_client()
    login_as(client, other_user.id)

    with template_rendered.connected_to(record_template, app):
        response = client.get("/borrower/")

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert len(captured) == 1

    context = captured[0]

    assert context["active_loan_count"] == 0
    assert context["pending_count"] == 0
    assert context["overdue_installment_count"] == 0
    assert context["outstanding_balance"] == Decimal("0.00")
    assert context["warnings"] == []

    assert "Other Borrower" in html
    assert "other-borrower@example.com" in html

    assert "Test Borrower" not in html
    assert "borrower@example.com" not in html.replace(
        "other-borrower@example.com", ""
    )

    assert "₱0.00" in html
    assert "₱3,000.00" not in html
    assert "Borrower has an existing active loan." not in html
