from datetime import date, timedelta
from decimal import Decimal
from app.services.loan_approval_service import approve_loan

import pytest

from app.models import Loan

# Reuse the app, records, loans and helpers from the other owner tests.
from test_lender_applications import loans  # noqa: F401
from test_lender_owner import app, form_token, records, signed_in  # noqa: F401


def application_path(loan_id):
    return f"/owner/applications/{loan_id}"


def approve_path(loan_id):
    return f"/owner/applications/{loan_id}/approve"


def approval_data(token, **changes):
    data = {
        "principal": "15000.00",
        "monthly_interest_rate": "2.0000",
        "term_months": "6",
        "first_due_date": (date.today() + timedelta(days=30)).isoformat(),
        "csrf_token": token,
    }
    data.update(changes)
    return data


def test_pending_page_shows_form_with_requested_terms(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert approve_path(loans["mine"]) in response.text
    assert 'value="15000.00"' in response.text
    assert 'value="2.0000"' in response.text
    assert 'value="6"' in response.text


def test_owner_approves_with_confirmed_terms(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token, principal="12000.00", term_months="4"),
    )

    assert response.status_code == 302

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "approved"
    assert loan.principal == Decimal("12000.00")
    assert loan.term_months == 4
    assert len(loan.installments) == 4
    assert loan.approved_at is not None


def test_approved_page_hides_the_form(app, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))
    client.post(approve_path(loans["mine"]), data=approval_data(token))

    response = client.get(application_path(loans["mine"]))

    assert "Application approved" in response.text
    assert approve_path(loans["mine"]) not in response.text


@pytest.mark.parametrize(
    "changes",
    [
        {"principal": "0"},
        {"principal": "-100"},
        {"principal": "abc"},
        {"principal": "NaN"},
        {"principal": "sNaN"},
        {"principal": "Infinity"},
        {"principal": "100.555"},
        {"monthly_interest_rate": "-1"},
        {"monthly_interest_rate": "101"},
        {"monthly_interest_rate": "1.23456"},
        {"term_months": "0"},
        {"term_months": "361"},
        {"term_months": "2.5"},
        {"first_due_date": ""},
        {"first_due_date": "not-a-date"},
        {"first_due_date": date.today().isoformat()},
    ],
)
def test_invalid_terms_leave_application_pending(
    app, session, records, loans, changes
):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token, **changes),
    )

    assert response.status_code == 400

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "pending"
    assert loan.installments == []


def test_missing_csrf_token_is_rejected(app, session, records, loans):
    client = signed_in(app, records["owner"])

    response = client.post(approve_path(loans["mine"]), data=approval_data(""))

    assert response.status_code == 400

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "pending"


def test_owner_cannot_approve_other_lenders_application(
    app, session, records, loans
):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(approve_path(loans["theirs"]), data=approval_data(token))

    assert response.status_code == 404

    session.expire_all()
    assert session.get(Loan, loans["theirs"]).status == "pending"


def test_borrower_cannot_approve(app, session, records, loans):
    client = signed_in(app, records["borrower"])
    token = form_token(client, "/")

    response = client.post(approve_path(loans["mine"]), data=approval_data(token))

    assert response.status_code == 403

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "pending"


def test_application_cannot_be_approved_twice(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    first = client.post(approve_path(loans["mine"]), data=approval_data(token))
    second = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token),
        follow_redirects=True,
    )

    assert first.status_code == 302
    assert "Only pending loans can be approved." in second.text

    session.expire_all()
    assert len(session.get(Loan, loans["mine"]).installments) == 6

def test_owner_can_approve_a_120_month_term(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token, term_months="120"),
    )

    assert response.status_code == 302

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "approved"
    assert loan.term_months == 120
    assert len(loan.installments) == 120


def test_form_refuses_a_121_month_term(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token, term_months="121"),
    )

    assert response.status_code == 400
    assert "Enter 1 to 120 months." in response.text

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "pending"
    assert loan.installments == []


def test_term_box_stops_at_120(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert 'max="120"' in response.text


def test_backend_still_refuses_a_121_month_term(app, session, records, loans):
    with pytest.raises(ValueError, match="Loan term cannot exceed 120 months"):
        approve_loan(
            loan_id=loans["mine"],
            actor_user_id=records["owner"],
            approved_principal=Decimal("15000.00"),
            monthly_interest_rate=Decimal("2.0000"),
            term_months=121,
            first_due_date=date.today() + timedelta(days=30),
        )

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "pending"
    assert loan.installments == []