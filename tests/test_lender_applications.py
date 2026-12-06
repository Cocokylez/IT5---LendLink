from decimal import Decimal

import pytest

from app.models import BorrowerProfile, Loan

# Reuse the app, sample records and sign-in helper from the dashboard tests.
from test_lender_owner import app, records, signed_in  # noqa: F401


def applications_path(lender_id):
    return f"/owner/lenders/{lender_id}/applications"


@pytest.fixture
def loans(session, records):
    profile = BorrowerProfile(
        user_id=records["borrower"],
        first_name="Jamie",
        last_name="Reyes",
    )
    session.add(profile)
    session.flush()

    mine = Loan(
        borrower_profile_id=profile.id,
        lender_id=records["mine"],
        principal=Decimal("15000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
    )
    theirs = Loan(
        borrower_profile_id=profile.id,
        lender_id=records["theirs"],
        principal=Decimal("99999.00"),
        monthly_interest_rate=Decimal("3.0000"),
        term_months=12,
        status="pending",
    )

    session.add_all([mine, theirs])
    session.commit()

    return {"mine": mine.id, "theirs": theirs.id}


def test_dashboard_links_to_own_applications(app, records):
    client = signed_in(app, records["owner"])
    response = client.get("/owner/")

    assert response.status_code == 200
    assert applications_path(records["mine"]) in response.text
    assert applications_path(records["theirs"]) not in response.text


def test_owner_sees_only_their_lenders_applications(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(applications_path(records["mine"]))

    assert response.status_code == 200
    assert "Jamie" in response.text
    assert "Reyes" in response.text
    assert "15,000.00" in response.text
    assert "2.0000%" in response.text
    assert "99,999.00" not in response.text


def test_owner_cannot_view_other_lenders_applications(app, records, loans):
    client = signed_in(app, records["owner"])

    assert client.get(applications_path(records["theirs"])).status_code == 404
    assert client.get(applications_path(999999)).status_code == 404


def test_anonymous_is_sent_to_login(app, records):
    path = applications_path(records["mine"])

    assert app.test_client().get(path).status_code == 302


def test_borrower_cannot_view_applications(app, records):
    client = signed_in(app, records["borrower"])
    path = applications_path(records["mine"])

    assert client.get(path).status_code == 403


def test_lender_without_applications_shows_message(app, records):
    client = signed_in(app, records["owner"])
    response = client.get(applications_path(records["mine"]))

    assert response.status_code == 200
    assert "No loan applications" in response.text