from datetime import date
from decimal import Decimal

import pytest

from app.models import Loan, Installment
from app.services.loan_warning_service import (
    get_borrower_loan_warnings,
)


def test_borrower_without_active_loans(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])
    loan.status = "completed"
    session.commit()

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 1),
    )

    assert result["active_loan_count"] == 0
    assert result["overdue_installment_count"] == 0
    assert result["has_active_loans"] is False
    assert result["has_multiple_active_loans"] is False
    assert result["has_overdue_installments"] is False
    assert result["warnings"] == []


def test_borrower_with_one_active_loan(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 1),
    )

    assert result["active_loan_count"] == 1
    assert result["has_active_loans"] is True
    assert result["has_multiple_active_loans"] is False
    assert result["has_overdue_installments"] is False
    assert len(result["warnings"]) == 1


def test_borrower_with_multiple_active_loans(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    second_loan = Loan(
        borrower_profile_id=loan.borrower_profile_id,
        lender_id=loan.lender_id,
        principal=Decimal("5000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="active",
    )

    session.add(second_loan)
    session.commit()

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 1),
    )

    assert result["active_loan_count"] == 2
    assert result["has_multiple_active_loans"] is True


def test_overdue_installment_warning(session, active_loan):
    loan = session.get(Loan, active_loan["loan_id"])

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 16),
    )

    assert result["overdue_installment_count"] == 1
    assert result["has_overdue_installments"] is True
    assert len(result["warnings"]) == 2


def test_installment_due_today_is_not_overdue(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 15),
    )

    assert result["overdue_installment_count"] == 0
    assert result["has_overdue_installments"] is False


def test_partially_paid_installment_remains_overdue(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    installment = loan.installments[0]

    installment.amount_paid = Decimal("500.00")
    session.commit()

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 16),
    )

    assert result["overdue_installment_count"] == 1
    assert result["has_overdue_installments"] is True


def test_fully_paid_installment_is_not_overdue(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    installment = loan.installments[0]

    installment.amount_paid = installment.amount_due
    installment.status = "paid"
    session.commit()

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 16),
    )

    assert result["overdue_installment_count"] == 0
    assert result["has_overdue_installments"] is False


def test_warning_service_does_not_modify_installment_status(
    session, active_loan
):
    loan = session.get(Loan, active_loan["loan_id"])
    installment = loan.installments[0]

    original_status = installment.status

    result = get_borrower_loan_warnings(
        loan.borrower_profile_id,
        as_of=date(2026, 1, 16),
    )

    session.refresh(installment)

    assert result["has_overdue_installments"] is True
    assert installment.status == original_status


def test_nonexistent_borrower_profile(session):
    with pytest.raises(
        ValueError,
        match="Borrower profile not found",
    ):
        get_borrower_loan_warnings(
            borrower_profile_id=999999,
        )