
from urllib.parse import urlsplit

from app.models import User, BorrowerProfile, Loan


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
