import re
from decimal import Decimal

from app.models import Installment, Payment, PaymentAllocation

# Reuse the sign-in helper from the payment route tests.
from test_payments_routes import signed_in

# The test loan (tests/conftest.py) has 3 installments of 1,000.00.


def record_path(active_loan):
    return f"/payments/loan/{active_loan['loan_id']}/record"


def payment_form_tokens(client, path):
    """Open the record form and return its CSRF and submission tokens."""
    response = client.get(path)
    assert response.status_code == 200

    csrf_token = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"', response.text
    )
    submission_token = re.search(
        r'name="submission_token"[^>]*value="([^"]+)"', response.text
    )
    assert csrf_token is not None
    assert submission_token is not None

    return csrf_token.group(1), submission_token.group(1)


def payment_data(csrf_token, submission_token):
    return {
        "amount": "400.00",
        "payment_date": "2026-01-10",
        "csrf_token": csrf_token,
        "submission_token": submission_token,
    }


def first_installment_paid(session, active_loan):
    session.expire_all()
    return session.get(
        Installment, active_loan["installment_ids"][0]
    ).amount_paid


def test_each_form_gets_its_own_token(app, active_loan):
    client = signed_in(app, active_loan["owner_user_id"])
    path = record_path(active_loan)

    _, first = payment_form_tokens(client, path)
    _, second = payment_form_tokens(client, path)

    assert len(first) >= 32
    assert first != second


def test_double_click_records_and_allocates_once(app, active_loan, session):
    client = signed_in(app, active_loan["owner_user_id"])
    path = record_path(active_loan)
    data = payment_data(*payment_form_tokens(client, path))

    first = client.post(path, data=data, follow_redirects=True)
    second = client.post(path, data=data, follow_redirects=True)

    assert "Payment recorded successfully." in first.text
    assert "This payment was already recorded." in second.text

    assert session.query(Payment).count() == 1
    assert session.query(PaymentAllocation).count() == 1
    assert first_installment_paid(session, active_loan) == Decimal("400.00")


def test_two_forms_with_the_same_amount_are_both_recorded(
    app, active_loan, session
):
    client = signed_in(app, active_loan["owner_user_id"])
    path = record_path(active_loan)

    for _ in range(2):
        data = payment_data(*payment_form_tokens(client, path))
        assert client.post(path, data=data).status_code == 302

    assert session.query(Payment).count() == 2
    assert first_installment_paid(session, active_loan) == Decimal("800.00")


def test_form_without_a_token_records_nothing(app, active_loan, session):
    client = signed_in(app, active_loan["owner_user_id"])
    path = record_path(active_loan)
    csrf_token, _ = payment_form_tokens(client, path)

    data = payment_data(csrf_token, "")
    del data["submission_token"]

    response = client.post(path, data=data)

    assert response.status_code == 400
    assert "The form expired. Please try again." in response.text
    assert session.query(Payment).count() == 0

    # The form comes back with a new token, so the owner can send it again.
    assert re.search(
        r'name="submission_token"[^>]*value="([^"]+)"', response.text
    )