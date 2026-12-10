from datetime import date, datetime, timezone
import re

import pytest

from app.models import Lender, Loan, LoanOffering, Payment, User
from app.services.disbursement_service import record_disbursement
from app.services.loan_approval_service import approve_loan
from app.services.loan_offering_service import (
    create_loan_offering,
    set_loan_offering_status,
    update_loan_offering,
)
from app.services.loan_rejection_service import reject_loan
from app.services.payment_reversal_service import reverse_payment
from app.services.payment_service import record_payment
from app.services.reporting_service import get_lender_report, get_overdue_installments


OFFERING = {
    "name": "Restricted offering",
    "description": None,
    "minimum_amount": 100,
    "maximum_amount": 10000,
    "monthly_interest_rate": 1,
    "minimum_term_months": 1,
    "maximum_term_months": 12,
}


@pytest.fixture(params=[Lender.STATUS_PENDING, Lender.STATUS_REJECTED])
def restricted_lender(request, session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])
    lender = loan.lender
    lender.status = request.param
    if lender.status == Lender.STATUS_REJECTED:
        lender.rejection_reason = "Missing <license> document"

    offering = LoanOffering(lender=lender, **OFFERING)
    payment = Payment(
        loan_id=loan.id,
        amount=100,
        payment_date=date(2026, 1, 15),
        recorded_by_user_id=lender.owner_user_id,
    )
    session.add_all([offering, payment])
    session.commit()
    return lender, loan, offering, payment


def test_owner_status_and_all_operational_routes(app, session, restricted_lender):
    lender, loan, offering, payment = restricted_lender
    client = app.test_client()
    login_page = client.get("/login")
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', login_page.data)[1]
    status_page = client.post(
        "/login",
        data={
            "email": lender.owner.email,
            "password": "test-password",
            "csrf_token": token.decode(),
        },
        follow_redirects=True,
    )
    assert status_page.status_code == 200
    assert b"Registration status" in status_page.data
    assert lender.status.title().encode() in status_page.data
    if lender.status == Lender.STATUS_REJECTED:
        assert b"Missing &lt;license&gt; document" in status_page.data
    token = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', status_page.data)[1]
    assert b'href="/reports/"' not in status_page.data
    assert b'href="/payments/"' not in status_page.data
    assert b"Manage profile" not in status_page.data
    assert client.get("/payments/").status_code == 403
    assert client.get("/reports/").status_code == 403

    approved = Lender(
        name="Approved sibling", owner=lender.owner, status=Lender.STATUS_APPROVED
    )
    session.add(approved)
    session.commit()
    assert client.get(f"/owner/lenders/{approved.id}/profile").status_code == 200
    assert client.get("/payments/").status_code == 200
    assert client.get("/reports/").status_code == 200
    assert client.get(f"/reports/?lender_id={lender.id}").status_code == 404

    ids = {
        "lender_id": lender.id, "loan_id": loan.id,
        "offering_id": offering.id, "payment_id": payment.id,
    }
    route_adapter = app.url_map.bind("localhost")
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith(("lender.", "payments.")) or not rule.arguments:
            continue
        path = route_adapter.build(rule.endpoint, {key: ids[key] for key in rule.arguments})
        for method in rule.methods & {"GET", "POST"}:
            response = client.open(path, method=method, data={"csrf_token": token.decode()})
            assert response.status_code == 404, (method, path)


def test_direct_services_require_approved_lender(restricted_lender):
    lender, loan, offering, payment = restricted_lender
    actor = lender.owner_user_id
    today = date.today()
    operations = (
        (create_loan_offering, (lender.id, actor), OFFERING),
        (update_loan_offering, (offering.id, actor), OFFERING),
        (set_loan_offering_status, (offering.id, actor, False), {}),
        (approve_loan, (loan.id, actor, 100, 1, 6, today), {}),
        (reject_loan, (loan.id, actor, "Reason"), {}),
        (record_disbursement, (loan.id, 100, datetime.now(timezone.utc), actor), {}),
        (record_payment, (loan.id, 100, today, actor), {}),
        (reverse_payment, (payment.id, "Reason", actor), {}),
        (get_lender_report, (lender.id,), {"actor_user_id": actor}),
        (get_overdue_installments, (lender.id,), {"actor_user_id": actor}),
    )
    for operation, args, kwargs in operations:
        with pytest.raises(PermissionError):
            operation(*args, **kwargs)


@pytest.mark.parametrize("role, active", [
    (User.ROLE_OWNER, False),
    (User.ROLE_BORROWER, True),
    (User.ROLE_ADMIN, True),
])
def test_operational_access_requires_active_owner(session, active_loan, role, active):
    lender = session.get(Loan, active_loan["loan_id"]).lender
    lender.owner.role = role
    lender.owner.is_active = active
    session.commit()
    with pytest.raises(PermissionError):
        get_lender_report(lender.id, actor_user_id=lender.owner_user_id)
