
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models import (
    BorrowerProfile,
    Lender,
    Loan,
    Installment,
    Payment,
    PaymentAllocation,
    User,
)
from app.services.datetime_utils import ph_today
from app.services.payment_service import record_payment
from app.services.payment_reversal_service import reverse_payment


def signed_in(app, user_id):
    from flask import g, has_app_context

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


@pytest.fixture
def other_owners_loan(session, active_loan):
    other_owner = User(
        email="other-owner@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")

    session.add(other_owner)
    session.flush()

    other_lender = Lender(
        name="Other Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )
    session.add(other_lender)
    session.flush()

    other_borrower_user = User(
        email="other-borrower@example.com",
        role="borrower",
    )
    other_borrower_user.set_password("test-password")

    session.add(other_borrower_user)
    session.flush()

    other_borrower = BorrowerProfile(
        user_id=other_borrower_user.id,
        first_name="Restricted",
        last_name="Customer",
    )

    session.add(other_borrower)
    session.flush()

    original_loan = session.get(
        Loan, active_loan["loan_id"]
    )

    other_loan = Loan(
        borrower_profile_id=other_borrower.id,
        lender_id=other_lender.id,
        principal=original_loan.principal,
        monthly_interest_rate=original_loan.monthly_interest_rate,
        term_months=original_loan.term_months,
        status="active",
        disbursed_at=datetime.now(timezone.utc),
    )

    session.add(other_loan)
    session.flush()

    original_installments = (
        session.query(Installment)
        .filter_by(loan_id=original_loan.id)
        .order_by(Installment.installment_number)
        .all()
    )

    for installment in original_installments:
        session.add(
            Installment(
                loan_id=other_loan.id,
                installment_number=installment.installment_number,
                due_date=installment.due_date,
                amount_due=installment.amount_due,
                amount_paid=Decimal("0.00"),
                status=installment.status,
            )
        )

    session.commit()

    return {
        "loan_id": other_loan.id,
        "owner_user_id": other_owner.id,
    }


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

    assert payment.amount == Decimal("400.00")
    assert payment.reference_number == "TEST-001"


def test_owner_cannot_access_another_owners_loan(
    app, active_loan, other_owners_loan
):
    client = signed_in(app, active_loan["owner_user_id"])
    other_loan_id = other_owners_loan["loan_id"]

    assert client.get(
        f"/payments/loan/{other_loan_id}"
    ).status_code == 404

    assert client.get(
        f"/payments/loan/{other_loan_id}/history"
    ).status_code == 404

    assert client.get(
        f"/payments/loan/{other_loan_id}/record"
    ).status_code == 404


def test_owner_cannot_record_payment_for_another_owners_loan(
    app, active_loan, other_owners_loan, session
):
    client = signed_in(app, active_loan["owner_user_id"])

    own_path = (
        f"/payments/loan/{active_loan['loan_id']}/record"
    )

    other_loan_id = other_owners_loan["loan_id"]
    other_path = f"/payments/loan/{other_loan_id}/record"

    token = form_token(client, own_path)

    response = client.post(
        other_path,
        data={
            "amount": "400.00",
            "payment_date": ph_today().isoformat(),
            "reference_number": "UNAUTHORIZED-001",
            "notes": "Unauthorized payment attempt",
            "csrf_token": token,
        },
    )

    assert response.status_code == 404

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0

    session.expire_all()

    installments = session.query(Installment).filter_by(
        loan_id=other_loan_id
    ).all()

    assert installments

    assert all(
        installment.amount_paid == Decimal("0.00")
        for installment in installments
    )


def test_payment_dashboard_only_shows_owned_loans(
    app, active_loan, other_owners_loan
):
    client = signed_in(app, active_loan["owner_user_id"])

    response = client.get("/payments/")

    assert response.status_code == 200
    assert "Test" in response.text
    assert "Borrower" in response.text
    assert "Restricted" not in response.text
    assert "Customer" not in response.text

    other_client = signed_in(
        app, other_owners_loan["owner_user_id"]
    )

    other_response = other_client.get("/payments/")

    assert other_response.status_code == 200
    assert "Restricted" in other_response.text
    assert "Customer" in other_response.text


@pytest.mark.parametrize(
    "amount",
    [
        "",
        "invalid",
        "0",
        "-100.00",
        "100.001",
        "10000000000.00",
    ],
)
def test_invalid_payment_form_amount_is_rejected(
    app, active_loan, session, amount
):
    loan_id = active_loan["loan_id"]

    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{loan_id}/record"
    token = form_token(client, path)

    response = client.post(
        path,
        data={
            "amount": amount,
            "payment_date": ph_today().isoformat(),
            "reference_number": "INVALID-001",
            "notes": "Invalid amount test",
            "csrf_token": token,
        },
    )

    assert response.status_code in (200, 400)

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0

    session.expire_all()

    installments = session.query(Installment).filter_by(
        loan_id=loan_id
    ).all()

    assert all(
        installment.amount_paid == Decimal("0.00")
        for installment in installments
    )


def test_future_payment_form_date_is_rejected(
    app, active_loan, session
):
    loan_id = active_loan["loan_id"]

    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{loan_id}/record"
    token = form_token(client, path)

    tomorrow = ph_today() + timedelta(days=1)

    response = client.post(
        path,
        data={
            "amount": "400.00",
            "payment_date": tomorrow.isoformat(),
            "reference_number": "FUTURE-001",
            "notes": "Future date test",
            "csrf_token": token,
        },
    )

    assert response.status_code in (200, 400)

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0


def test_payment_post_requires_csrf_token(
    app, active_loan, session
):
    client = signed_in(app, active_loan["owner_user_id"])
    path = f"/payments/loan/{active_loan['loan_id']}/record"

    response = client.post(
        path,
        data={
            "amount": "400.00",
            "payment_date": ph_today().isoformat(),
            "reference_number": "NO-CSRF-001",
            "notes": "Missing CSRF token",
        },
    )

    assert response.status_code == 400
    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0


def test_payment_history_displays_philippine_timestamp(
    app, active_loan, session
):
    loan_id = active_loan["loan_id"]
    owner_id = active_loan["owner_user_id"]

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_id,
        reference_number="TIMESTAMP-001",
    )

    payment.created_at = datetime(
        2026, 12, 6, 16, 30, 0,
        tzinfo=timezone.utc,
    )

    session.commit()

    client = signed_in(app, owner_id)

    response = client.get(
        f"/payments/loan/{loan_id}/history"
    )

    assert response.status_code == 200
    assert "TIMESTAMP-001" in response.text
    assert "Dec 07, 2026 12:30:00 AM (PHT)" in response.text


def test_payment_history_displays_reversal_timestamp(
    app, active_loan, session
):
    loan_id = active_loan["loan_id"]
    owner_id = active_loan["owner_user_id"]

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_id,
        reference_number="REVERSAL-001",
    )

    reversal = reverse_payment(
        payment_id=payment.id,
        reason="Incorrect payment entry.",
        reversed_by_user_id=owner_id,
        as_of=ph_today(),
    )

    reversal.reversed_at = datetime(
        2026, 12, 6, 17, 45, 0,
        tzinfo=timezone.utc,
    )

    session.commit()

    client = signed_in(app, owner_id)

    response = client.get(
        f"/payments/loan/{loan_id}/history"
    )

    assert response.status_code == 200
    assert "REVERSAL-001" in response.text
    assert "Dec 07, 2026 01:45:00 AM (PHT)" in response.text
