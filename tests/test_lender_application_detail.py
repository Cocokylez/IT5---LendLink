from datetime import date
from decimal import Decimal

from app.services.loan_approval_service import approve_loan

# Reuse the app, records, loans and sign-in helper from the other owner tests.
from test_lender_applications import loans  # noqa: F401
from test_lender_owner import app, records, signed_in  # noqa: F401


def application_path(loan_id):
    return f"/owner/applications/{loan_id}"


def test_owner_sees_borrower_and_terms(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert response.status_code == 200
    assert "Jamie Reyes" in response.text
    assert "borrower@example.com" in response.text
    assert "15,000.00" in response.text
    assert "2.0000%" in response.text
    assert "6 months" in response.text
    assert "Pending" in response.text


def test_pending_application_shows_estimate(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    # 15,000.00 at 2% a month for 6 months.
    assert "2,800.00" in response.text
    assert "1,800.00" in response.text
    assert "16,800.00" in response.text
    assert "created when the application is approved" in response.text


def test_approved_application_shows_schedule(app, records, loans):
    approve_loan(
        loan_id=loans["mine"],
        actor_user_id=records["owner"],
        approved_principal=Decimal("15000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        first_due_date=date(2027, 1, 15),
    )

    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert response.status_code == 200
    assert "Approved" in response.text
    assert "Jan 15, 2027" in response.text
    assert "Jun 15, 2027" in response.text
    assert "Estimate for the requested terms" not in response.text


def test_list_links_to_application(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(f"/owner/lenders/{records['mine']}/applications")

    assert application_path(loans["mine"]) in response.text
    assert application_path(loans["theirs"]) not in response.text


def test_owner_cannot_view_other_lenders_application(app, records, loans):
    client = signed_in(app, records["owner"])

    assert client.get(application_path(loans["theirs"])).status_code == 404
    assert client.get(application_path(999999)).status_code == 404


def test_borrower_cannot_view_application(app, records, loans):
    client = signed_in(app, records["borrower"])

    assert client.get(application_path(loans["mine"])).status_code == 403


def test_anonymous_is_sent_to_login_from_application(app, records, loans):
    response = app.test_client().get(application_path(loans["mine"]))

    assert response.status_code == 302