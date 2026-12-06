import re

from app.models import Lender, Loan, Payment, User


def signed_in(app, user_id):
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


def test_anonymous_cannot_access_payments_dashboard(app):
    response = app.test_client().get("/payments/")

    assert response.status_code == 302


def test_borrower_cannot_access_payments_dashboard(
    app, active_loan, session
):
    borrower = session.query(User).filter_by(
        email="borrower@example.com"
    ).one()

    client = signed_in(app, borrower.id)

    response = client.get("/payments/")

    assert response.status_code == 403


def test_owner_can_view_payments_dashboard(app, active_loan):
    client = signed_in(app, active_loan["owner_user_id"])

    response = client.get("/payments/")

    assert response.status_code == 200
    assert "Payments Dashboard" in response.text
    assert "Test" in response.text
    assert "Borrower" in response.text


def test_owner_can_view_loan_details(app, active_loan):
    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{active_loan['loan_id']}"

    response = client.get(path)

    assert response.status_code == 200
    assert "Repayment Schedule" in response.text


def test_owner_can_view_payment_history(app, active_loan):
    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{active_loan['loan_id']}/history"

    response = client.get(path)

    assert response.status_code == 200
    assert "Payment History" in response.text


def test_pending_loan_cannot_accept_payment(
    app, active_loan, pending_loan
):
    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{pending_loan}/record"

    response = client.get(path)

    assert response.status_code == 302


def test_owner_can_record_payment(
    app, active_loan, session
):
    loan_id = active_loan["loan_id"]
    owner_id = active_loan["owner_user_id"]

    client = signed_in(app, owner_id)
    path = f"/payments/loan/{loan_id}/record"
    token = form_token(client, path)

    response = client.post(
        path,
        data={
            "amount": "400.00",
            "payment_date": "2026-01-10",
            "reference_number": "TEST-001",
            "notes": "Test payment",
            "csrf_token": token,
        },
    )

    assert response.status_code == 302

    payment = session.query(Payment).filter_by(
        loan_id=loan_id
    ).one()

    assert payment.amount == 400
    assert payment.reference_number == "TEST-001"

def test_owner_cannot_access_another_owners_loan(
    app, active_loan, session
    ):
    # Create another owner.
    other_owner = User(
        email="other-owner@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")

    session.add(other_owner)
    session.flush()

    # Create a lender belonging to the other owner.
    from app.models import Lender

    other_lender = Lender(
        name="Other Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )
    session.add(other_lender)
    session.flush()

    # Create a loan belonging to that lender.
    original_loan = session.get(
        Loan, active_loan["loan_id"]
    )

    other_loan = Loan(
        borrower_profile_id=original_loan.borrower_profile_id,
        lender_id=other_lender.id,
        principal=original_loan.principal,
        monthly_interest_rate=original_loan.monthly_interest_rate,
        term_months=original_loan.term_months,
        status="active",
    )

    session.add(other_loan)
    session.commit()

    # The original owner must not access the other owner's loan.
    client = signed_in(app, active_loan["owner_user_id"])

    assert client.get(
        f"/payments/loan/{other_loan.id}"
    ).status_code == 404

    assert client.get(
        f"/payments/loan/{other_loan.id}/history"
    ).status_code == 404

    assert client.get(
        f"/payments/loan/{other_loan.id}/record"
    ).status_code == 404
