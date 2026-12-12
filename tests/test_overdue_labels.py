import re
from datetime import date

import pytest

from app.services.payment_service import record_payment

# Reuse the sign-in helper from the payment route tests.
from test_payments_routes import signed_in

# The test loan (tests/conftest.py) has 3 installments of 1,000.00,
# due Jan 15, Feb 15 and Mar 15, 2026.


@pytest.fixture
def today_is(monkeypatch):
    """Pretend today's Philippine date is `day` on both owner pages."""

    def set_today(day):
        monkeypatch.setattr("app.payments.routes.ph_today", lambda: day)
        monkeypatch.setattr("app.lender.routes.ph_today", lambda: day)

    return set_today


def pay(active_loan, amount):
    record_payment(
        loan_id=active_loan["loan_id"],
        amount=amount,
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=active_loan["owner_user_id"],
    )


def schedule_rows(html):
    """Return the rows of the repayment schedule table."""
    body = html.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    return re.findall(r"<tr>(.*?)</tr>", body, re.S)


def payment_page_labels(client, loan_id):
    response = client.get(f"/payments/loan/{loan_id}")
    assert response.status_code == 200

    return [
        re.search(r'class="badge[^"]*">\s*(\w+)\s*</span>', row).group(1)
        for row in schedule_rows(response.text)
    ]


def application_page_labels(client, loan_id):
    response = client.get(f"/owner/applications/{loan_id}")
    assert response.status_code == 200

    # The status is the last cell of each row.
    return [
        re.findall(r"<td[^>]*>\s*(.*?)\s*</td>", row, re.S)[-1]
        for row in schedule_rows(response.text)
    ]


def test_unpaid_installment_is_overdue_after_its_due_date(
    app, active_loan, today_is
):
    today_is(date(2026, 2, 15))
    client = signed_in(app, active_loan["owner_user_id"])

    assert payment_page_labels(client, active_loan["loan_id"]) == [
        "Overdue",   # due Jan 15, nothing paid
        "Pending",   # due today, so not overdue yet
        "Upcoming",  # due Mar 15
    ]


def test_partly_paid_installment_is_still_overdue(
    app, active_loan, today_is
):
    pay(active_loan, "400.00")
    today_is(date(2026, 2, 15))
    client = signed_in(app, active_loan["owner_user_id"])

    assert payment_page_labels(client, active_loan["loan_id"]) == [
        "Overdue",   # 600.00 of it is still unpaid after Jan 15
        "Pending",
        "Upcoming",
    ]


def test_paid_installment_keeps_paid_status(app, active_loan, today_is):
    pay(active_loan, "1000.00")
    today_is(date(2026, 1, 20))
    client = signed_in(app, active_loan["owner_user_id"])

    assert payment_page_labels(client, active_loan["loan_id"]) == [
        "Paid",      # fully paid, so never overdue
        "Upcoming",
        "Upcoming",
    ]


def test_application_page_uses_the_same_rule(app, active_loan, today_is):
    today_is(date(2026, 2, 15))
    client = signed_in(app, active_loan["owner_user_id"])

    assert application_page_labels(client, active_loan["loan_id"]) == [
        "Overdue",
        "Pending",
        "Upcoming",
    ]