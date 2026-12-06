from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.models import Loan

# Reuse the app, records, loans and helpers from the other owner tests.
from test_lender_applications import loans  # noqa: F401
from test_lender_approval import application_path, approval_data, approve_path
from test_lender_owner import app, form_token, records, signed_in  # noqa: F401

PH_TIME = timezone(timedelta(hours=8))


def disburse_path(loan_id):
    return f"/owner/applications/{loan_id}/disburse"


def ph_time_string(moment):
    """Write a Philippine time the way the browser sends it."""
    return moment.astimezone(PH_TIME).strftime("%Y-%m-%dT%H:%M")


def disbursement_data(token, **changes):
    data = {
        "amount": "15000.00",
        "disbursed_at": ph_time_string(datetime.now(PH_TIME) - timedelta(hours=1)),
        "reference_number": "GCASH-1001",
        "csrf_token": token,
    }
    data.update(changes)
    return data


def approved(app, records, loans):
    """Sign in as the owner and approve the pending loan first."""
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))
    client.post(approve_path(loans["mine"]), data=approval_data(token))
    return client, token


def test_pending_page_has_no_disburse_form(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert disburse_path(loans["mine"]) not in response.text


def test_approved_page_shows_disburse_form(app, records, loans):
    client, _ = approved(app, records, loans)
    response = client.get(application_path(loans["mine"]))

    assert disburse_path(loans["mine"]) in response.text
    assert 'value="15000.00"' in response.text


def test_owner_records_disbursement(app, session, records, loans):
    client, token = approved(app, records, loans)
    typed = "2026-12-01T09:30"

    response = client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(
            token, disbursed_at=typed, reference_number="  GCASH-1001  "
        ),
    )

    assert response.status_code == 302

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "active"
    assert loan.disbursement.amount == Decimal("15000.00")
    assert loan.disbursement.reference_number == "GCASH-1001"
    # 09:30 Philippine time is 01:30 UTC.
    saved = loan.disbursement.disbursed_at.replace(tzinfo=None)
    assert saved == datetime(2026, 12, 1, 1, 30)


def test_disbursed_page_shows_details_and_no_form(app, records, loans):
    client, token = approved(app, records, loans)
    client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(token, disbursed_at="2026-12-01T09:30"),
    )

    response = client.get(application_path(loans["mine"]))

    assert "GCASH-1001" in response.text
    assert "Dec 01, 2026 09:30 AM" in response.text
    assert disburse_path(loans["mine"]) not in response.text


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": "0"},
        {"amount": "-5"},
        {"amount": "abc"},
        {"amount": "NaN"},
        {"amount": "100.555"},
        {"disbursed_at": ""},
        {"disbursed_at": "not-a-date"},
        {"disbursed_at": ph_time_string(datetime.now(PH_TIME) + timedelta(days=1))},
        {"reference_number": "x" * 101},
    ],
    ids=[
        "zero",
        "negative",
        "letters",
        "nan",
        "three-decimals",
        "no-time",
        "bad-time",
        "future-time",
        "long-reference",
    ],
)
def test_invalid_disbursement_leaves_loan_approved(
    app, session, records, loans, changes
):
    client, token = approved(app, records, loans)

    response = client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(token, **changes),
    )

    assert response.status_code == 400

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "approved"
    assert loan.disbursement is None


def test_amount_must_equal_principal(app, session, records, loans):
    client, token = approved(app, records, loans)

    response = client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(token, amount="14000.00"),
        follow_redirects=True,
    )

    assert "Disbursement amount must equal the approved loan principal." in response.text

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "approved"


def test_disburse_without_csrf_token_is_refused(app, session, records, loans):
    client, _ = approved(app, records, loans)

    response = client.post(disburse_path(loans["mine"]), data=disbursement_data(""))

    assert response.status_code == 400

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "approved"


def test_owner_cannot_disburse_other_lenders_loan(app, session, records, loans):
    client, token = approved(app, records, loans)

    response = client.post(
        disburse_path(loans["theirs"]),
        data=disbursement_data(token, amount="99999.00"),
    )

    assert response.status_code == 404

    session.expire_all()
    assert session.get(Loan, loans["theirs"]).disbursement is None


def test_borrower_cannot_disburse(app, session, records, loans):
    client = signed_in(app, records["borrower"])
    token = form_token(client, "/")

    response = client.post(disburse_path(loans["mine"]), data=disbursement_data(token))

    assert response.status_code == 403

    session.expire_all()
    assert session.get(Loan, loans["mine"]).disbursement is None


def test_pending_loan_cannot_be_disbursed(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(token),
        follow_redirects=True,
    )

    assert "Only approved loans can be disbursed." in response.text

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "pending"
    assert loan.disbursement is None


def test_loan_cannot_be_disbursed_twice(app, session, records, loans):
    client, token = approved(app, records, loans)

    first = client.post(disburse_path(loans["mine"]), data=disbursement_data(token))
    second = client.post(
        disburse_path(loans["mine"]),
        data=disbursement_data(token),
        follow_redirects=True,
    )

    assert first.status_code == 302
    assert "Only approved loans can be disbursed." in second.text

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "active"
    assert loan.disbursement.reference_number == "GCASH-1001"