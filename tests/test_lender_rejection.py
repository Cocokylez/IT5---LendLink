import pytest

from app.models import Loan

# Reuse the app, records, loans and helpers from the other owner tests.
from test_lender_applications import loans  # noqa: F401
from test_lender_approval import application_path, approval_data, approve_path
from test_lender_owner import app, form_token, records, signed_in  # noqa: F401


def reject_path(loan_id):
    return f"/owner/applications/{loan_id}/reject"


def test_pending_page_shows_reject_form(app, records, loans):
    client = signed_in(app, records["owner"])
    response = client.get(application_path(loans["mine"]))

    assert reject_path(loans["mine"]) in response.text
    assert "Reason for rejection" in response.text


def test_owner_rejects_with_reason(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        reject_path(loans["mine"]),
        data={"reason": "  Income could not be verified.  ", "csrf_token": token},
    )

    assert response.status_code == 302

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "rejected"
    assert loan.rejection_reason == "Income could not be verified."
    assert loan.installments == []


def test_rejected_page_shows_reason_and_no_forms(app, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))
    client.post(
        reject_path(loans["mine"]),
        data={"reason": "Income could not be verified.", "csrf_token": token},
    )

    response = client.get(application_path(loans["mine"]))

    assert "Income could not be verified." in response.text
    assert reject_path(loans["mine"]) not in response.text
    assert approve_path(loans["mine"]) not in response.text


@pytest.mark.parametrize(
    "reason",
    ["", "   ", "x" * 1001],
    ids=["empty", "only-spaces", "too-long"],
)
def test_invalid_reason_leaves_application_pending(
    app, session, records, loans, reason
):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        reject_path(loans["mine"]),
        data={"reason": reason, "csrf_token": token},
    )

    assert response.status_code == 400

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "pending"


def test_reject_without_csrf_token_is_refused(app, session, records, loans):
    client = signed_in(app, records["owner"])

    response = client.post(
        reject_path(loans["mine"]),
        data={"reason": "Income could not be verified."},
    )

    assert response.status_code == 400

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "pending"


def test_owner_cannot_reject_other_lenders_application(
    app, session, records, loans
):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))

    response = client.post(
        reject_path(loans["theirs"]),
        data={"reason": "Not ours to reject.", "csrf_token": token},
    )

    assert response.status_code == 404

    session.expire_all()
    assert session.get(Loan, loans["theirs"]).status == "pending"


def test_borrower_cannot_reject(app, session, records, loans):
    client = signed_in(app, records["borrower"])
    token = form_token(client, "/")

    response = client.post(
        reject_path(loans["mine"]),
        data={"reason": "Trying anyway.", "csrf_token": token},
    )

    assert response.status_code == 403

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "pending"


def test_approved_application_cannot_be_rejected(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))
    client.post(approve_path(loans["mine"]), data=approval_data(token))

    response = client.post(
        reject_path(loans["mine"]),
        data={"reason": "Too late.", "csrf_token": token},
        follow_redirects=True,
    )

    assert "Only pending loans can be rejected." in response.text

    session.expire_all()
    assert session.get(Loan, loans["mine"]).status == "approved"


def test_rejected_application_cannot_be_approved(app, session, records, loans):
    client = signed_in(app, records["owner"])
    token = form_token(client, application_path(loans["mine"]))
    client.post(
        reject_path(loans["mine"]),
        data={"reason": "Income could not be verified.", "csrf_token": token},
    )

    response = client.post(
        approve_path(loans["mine"]),
        data=approval_data(token),
        follow_redirects=True,
    )

    assert "Only pending loans can be approved." in response.text

    session.expire_all()
    loan = session.get(Loan, loans["mine"])
    assert loan.status == "rejected"
    assert loan.installments == []