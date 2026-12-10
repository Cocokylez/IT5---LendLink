from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.models import (
    User,
    Lender,
    Loan,
    Payment,
    Installment,
    Disbursement,
)
from app.services.reporting_service import (
    get_lender_report,
    get_overdue_installments,
)


def test_lender_report_counts_and_outstanding_balance(
    session, active_loan, pending_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    report = get_lender_report(loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert report["total_loans"] == 2
    assert report["active_loans"] == 1
    assert report["completed_loans"] == 0
    assert report["pending_applications"] == 1
    assert report["outstanding_balance"] == Decimal("3000.00")


def test_lender_report_collection_date_filter(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    session.add_all([
        Payment(
            loan_id=loan.id,
            amount=Decimal("200.00"),
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=active_loan["owner_user_id"],
        ),
        Payment(
            loan_id=loan.id,
            amount=Decimal("300.00"),
            payment_date=date(2026, 2, 10),
            recorded_by_user_id=active_loan["owner_user_id"],
        ),
    ])
    session.commit()

    report = get_lender_report(
        loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
    )

    assert report["total_collections"] == Decimal("300.00")


def test_lender_report_rejects_unknown_lender(active_loan):
    with pytest.raises(PermissionError):
        get_lender_report(999999, actor_user_id=active_loan["owner_user_id"])


def test_lender_report_financial_totals_include_completed_disbursed_loans(
    session, active_loan
):
    active = session.get(Loan, active_loan["loan_id"])

    completed = Loan(
        borrower_profile_id=active.borrower_profile_id,
        lender_id=active.lender_id,
        principal=Decimal("2000.00"),
        monthly_interest_rate=Decimal("10.0000"),
        term_months=1,
        status="completed",
    )
    approved = Loan(
        borrower_profile_id=active.borrower_profile_id,
        lender_id=active.lender_id,
        principal=Decimal("4000.00"),
        monthly_interest_rate=Decimal("0"),
        term_months=1,
        status="approved",
    )

    session.add_all([completed, approved])
    session.flush()

    session.add_all([
        Disbursement(
            loan_id=active.id,
            amount=Decimal("3000.00"),
            disbursed_at=datetime(
                2026, 1, 5, tzinfo=timezone.utc
            ),
            recorded_by_user_id=active_loan["owner_user_id"],
        ),
        Disbursement(
            loan_id=completed.id,
            amount=Decimal("2000.00"),
            disbursed_at=datetime(
                2026, 1, 6, tzinfo=timezone.utc
            ),
            recorded_by_user_id=active_loan["owner_user_id"],
        ),
    ])

    session.add(
        Installment(
            loan_id=completed.id,
            installment_number=1,
            due_date=date(2026, 2, 15),
            amount_due=Decimal("2200.00"),
            amount_paid=Decimal("2200.00"),
            status="paid",
        )
    )
    session.commit()

    report = get_lender_report(
        active.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
    )

    assert report["total_principal_disbursed"] == Decimal("5000.00")
    assert report["total_repayment_receivable"] == Decimal("5200.00")
    assert report["outstanding_balance"] == Decimal("3000.00")
    assert report["active_loans"] == 1
    assert report["completed_loans"] == 1

    # The approved but undisbursed loan is excluded from both totals.
    assert report["total_principal_disbursed"] != Decimal("9000.00")
    assert report["total_repayment_receivable"] != Decimal("9200.00")


def test_lender_report_overdue_summary_uses_remaining_balance(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    first = session.get(
        Installment,
        active_loan["installment_ids"][0],
    )
    second = session.get(
        Installment,
        active_loan["installment_ids"][1],
    )

    first.amount_paid = Decimal("250.00")
    second.amount_paid = Decimal("0.00")
    session.commit()

    report = get_lender_report(
        loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        as_of=date(2026, 2, 15),
    )

    # January is overdue; February is due today and is not overdue.
    assert report["overdue_installment_count"] == 1
    assert report["total_overdue_balance"] == Decimal("750.00")


def test_lender_report_excludes_other_lenders(session, active_loan):
    original_loan = session.get(Loan, active_loan["loan_id"])

    other_owner = User(
        email="other-owner@example.com",
        role="owner",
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

    other_loan = Loan(
        borrower_profile_id=original_loan.borrower_profile_id,
        lender_id=other_lender.id,
        principal=Decimal("500.00"),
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
            due_date=date(2026, 4, 15),
            amount_due=Decimal("500.00"),
            amount_paid=Decimal("0.00"),
            status="upcoming",
        )
    )

    session.add(
        Payment(
            loan_id=other_loan.id,
            amount=Decimal("100.00"),
            payment_date=date(2026, 4, 10),
            recorded_by_user_id=other_owner.id,
        )
    )
    session.commit()

    report = get_lender_report(original_loan.lender_id, actor_user_id=active_loan["owner_user_id"])

    assert report["total_loans"] == 1
    assert report["outstanding_balance"] == Decimal("3000.00")
    assert report["total_collections"] == Decimal("0")


def test_get_overdue_installments_returns_past_due_items(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    overdue = get_overdue_installments(
        loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        as_of=date(2026, 2, 15),
    )

    assert len(overdue) == 1
    assert all(
        item["due_date"] < date(2026, 2, 15)
        for item in overdue
    )


def test_get_overdue_installments_excludes_paid_items(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    first_installment = session.get(
        Installment,
        active_loan["installment_ids"][0],
    )
    first_installment.amount_paid = first_installment.amount_due
    session.commit()

    overdue = get_overdue_installments(
        loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        as_of=date(2026, 2, 15),
    )

    assert all(
        item["installment_id"] != first_installment.id
        for item in overdue
    )


def test_get_overdue_installments_excludes_other_lenders(
    session, active_loan
):
    original_loan = session.get(Loan, active_loan["loan_id"])

    other_owner = User(
        email="overdue-owner@example.com",
        role="owner",
    )
    other_owner.set_password("test-password")
    session.add(other_owner)
    session.flush()

    other_lender = Lender(
        name="Overdue Test Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )
    session.add(other_lender)
    session.flush()

    other_loan = Loan(
        borrower_profile_id=original_loan.borrower_profile_id,
        lender_id=other_lender.id,
        principal=Decimal("500.00"),
        monthly_interest_rate=Decimal("0"),
        term_months=1,
        status="active",
    )
    session.add(other_loan)
    session.flush()

    other_installment = Installment(
        loan_id=other_loan.id,
        installment_number=1,
        due_date=date(2026, 1, 1),
        amount_due=Decimal("500.00"),
        amount_paid=Decimal("0.00"),
        status="overdue",
    )
    session.add(other_installment)
    session.commit()

    overdue = get_overdue_installments(
        original_loan.lender_id,
        actor_user_id=active_loan["owner_user_id"],
        as_of=date(2026, 2, 15),
    )

    assert all(
        item["loan_id"] != other_loan.id
        for item in overdue
    )


def test_get_overdue_installments_rejects_unknown_lender(active_loan):
    with pytest.raises(PermissionError):
        get_overdue_installments(999999, actor_user_id=active_loan["owner_user_id"])
