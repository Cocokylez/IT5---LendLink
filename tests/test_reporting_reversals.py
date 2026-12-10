from datetime import date
from decimal import Decimal
import re

from app.models import User, Lender, Loan, Installment
from app.services.payment_service import record_payment
from app.services.payment_reversal_service import reverse_payment
from app.services.reporting_service import get_lender_report


def make_payment(active_loan, amount, payment_date=date(2026, 1, 10)):
    return record_payment(
        loan_id=active_loan["loan_id"],
        amount=Decimal(amount),
        payment_date=payment_date,
        recorded_by_user_id=active_loan["owner_user_id"],
    )


def make_reversal(active_loan, payment):
    return reverse_payment(
        payment_id=payment.id,
        reason="Reporting regression verification",
        reversed_by_user_id=active_loan["owner_user_id"],
        as_of=date(2026, 1, 20),
    )


def test_report_excludes_reversed_payments(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    make_payment(active_loan, "400.00")
    reversed_payment = make_payment(active_loan, "600.00")

    make_reversal(active_loan, reversed_payment)

    report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert report["total_collections"] == Decimal("400.00")
    assert report["outstanding_balance"] == Decimal("2600.00")
    assert report["active_loans"] == 1


def test_report_returns_zero_when_all_payments_reversed(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    first_payment = make_payment(active_loan, "400.00")
    second_payment = make_payment(active_loan, "600.00")

    make_reversal(active_loan, first_payment)
    make_reversal(active_loan, second_payment)

    report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert report["total_collections"] == Decimal("0.00")
    assert report["outstanding_balance"] == Decimal("3000.00")
    assert report["active_loans"] == 1


def test_report_date_filter_excludes_reversed_payments(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    make_payment(active_loan, "100.00", date(2026, 1, 9))
    make_payment(active_loan, "200.00", date(2026, 1, 10))

    reversed_payment = make_payment(
        active_loan, "300.00", date(2026, 1, 12)
    )

    make_payment(active_loan, "400.00", date(2026, 1, 15))
    make_payment(active_loan, "500.00", date(2026, 1, 16))

    make_reversal(active_loan, reversed_payment)

    report = get_lender_report(
        loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        start_date=date(2026, 1, 10),
        end_date=date(2026, 1, 15),
    )

    assert report["total_collections"] == Decimal("600.00")
    assert report["outstanding_balance"] == Decimal("1800.00")

    all_time_report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert all_time_report["total_collections"] == Decimal("1200.00")


def test_report_reversal_preserves_lender_isolation(
    session, active_loan
):
    original_loan = session.get(Loan, active_loan["loan_id"])

    other_owner = User(
        email="report-reversal-owner@example.com",
        role=User.ROLE_OWNER,
    )
    other_owner.set_password("test-password")
    session.add(other_owner)
    session.flush()

    other_lender = Lender(
        name="Other Reversal Test Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )
    session.add(other_lender)
    session.flush()

    other_loan = Loan(
        borrower_profile_id=original_loan.borrower_profile_id,
        lender_id=other_lender.id,
        principal=Decimal("1000.00"),
        monthly_interest_rate=Decimal("0"),
        term_months=1,
        status="active",
    )
    session.add(other_loan)
    session.flush()

    session.add(
        Installment(
            loan_id=other_loan.id,
            installment_number=1,
            due_date=date(2026, 1, 15),
            amount_due=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="upcoming",
        )
    )
    session.commit()

    other_fixture = {
        "loan_id": other_loan.id,
        "owner_user_id": other_owner.id,
    }

    make_payment(active_loan, "400.00")
    own_reversed = make_payment(active_loan, "600.00")
    make_reversal(active_loan, own_reversed)

    make_payment(other_fixture, "200.00")
    other_reversed = make_payment(other_fixture, "300.00")
    make_reversal(other_fixture, other_reversed)

    own_report = get_lender_report(original_loan.lender_id, actor_user_id=active_loan["owner_user_id"])
    other_report = get_lender_report(other_lender.id, actor_user_id=other_owner.id)

    assert own_report["total_collections"] == Decimal("400.00")
    assert own_report["outstanding_balance"] == Decimal("2600.00")
    assert own_report["total_loans"] == 1

    assert other_report["total_collections"] == Decimal("200.00")
    assert other_report["outstanding_balance"] == Decimal("800.00")
    assert other_report["total_loans"] == 1


def test_report_after_completed_loan_reopening(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    make_payment(active_loan, "1000.00")
    final_payment = make_payment(active_loan, "2000.00")

    completed_report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert completed_report["completed_loans"] == 1
    assert completed_report["active_loans"] == 0
    assert completed_report["total_collections"] == Decimal("3000.00")
    assert completed_report["outstanding_balance"] == Decimal("0.00")

    make_reversal(active_loan, final_payment)

    reopened_report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert reopened_report["completed_loans"] == 0
    assert reopened_report["active_loans"] == 1
    assert reopened_report["total_collections"] == Decimal("1000.00")
    assert reopened_report["outstanding_balance"] == Decimal("2000.00")


def test_reports_dashboard_displays_net_collections(
    app, session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    make_payment(active_loan, "400.00")
    reversed_payment = make_payment(active_loan, "600.00")
    make_reversal(active_loan, reversed_payment)

    client = app.test_client()

    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(active_loan["owner_user_id"])
        flask_session["_fresh"] = True

    response = client.get(
        f"/reports/?lender_id={loan.lender_id}"
    )

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert re.search(
        r"Total Collections</h6>\s*<h3>&#8369;400\.00</h3>",
        html,
    )

    assert re.search(
        r"Total Outstanding Repayment Balance</h6>\s*<h3>&#8369;2,600\.00</h3>",
        html,
    )
