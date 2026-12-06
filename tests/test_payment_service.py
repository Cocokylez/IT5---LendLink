
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.extensions import db
from app.models import (
    User,
    Lender,
    BorrowerProfile,
    Loan,
    Installment,
    Payment,
    PaymentAllocation,
    PaymentReversal,
)
from app.services.payment_service import record_payment

from app.services.payment_reversal_service import reverse_payment

@pytest.fixture(autouse=True)
def fixed_business_date(monkeypatch):
    monkeypatch.setattr(
        "app.services.payment_service.ph_today",
        lambda: date(2026, 1, 20),
    )
@pytest.fixture
def active_loan(session):
    user = User(email="owner@example.com", role="owner")
    user.set_password("test-password")

    session.add(user)
    session.flush()

    lender = Lender(
        name="Test Lender",
        owner_user_id=user.id,
        status="approved",
    )
    session.add(lender)
    session.flush()

    borrower_user = User(email="borrower@example.com")
    borrower_user.set_password("test-password")
    session.add(borrower_user)
    session.flush()

    borrower = BorrowerProfile(
        user_id=borrower_user.id,
        first_name="Test",
        last_name="Borrower",
    )
    session.add(borrower)
    session.flush()

    loan = Loan(
        borrower_profile_id=borrower.id,
        lender_id=lender.id,
        principal=Decimal("3000.00"),
        monthly_interest_rate=Decimal("0"),
        term_months=3,
        status="active",
        disbursed_at=datetime.now(timezone.utc),
    )
    session.add(loan)
    session.flush()

    installments = [
        Installment(
            loan_id=loan.id,
            installment_number=1,
            due_date=date(2026, 1, 15),
            amount_due=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="pending",
        ),
        Installment(
            loan_id=loan.id,
            installment_number=2,
            due_date=date(2026, 2, 15),
            amount_due=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="upcoming",
        ),
        Installment(
            loan_id=loan.id,
            installment_number=3,
            due_date=date(2026, 3, 15),
            amount_due=Decimal("1000.00"),
            amount_paid=Decimal("0.00"),
            status="upcoming",
        ),
    ]
    session.add_all(installments)
    session.commit()

    return loan.id, user.id, [item.id for item in installments]

def test_partial_payment_updates_oldest_installment(
    session, active_loan
):
    loan_id, user_id, installment_ids = active_loan

    record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=user_id,
    )

    first = session.get(Installment, installment_ids[0])
    second = session.get(Installment, installment_ids[1])

    assert first.amount_paid == Decimal("400.00")
    assert second.amount_paid == Decimal("0.00")
    assert first.status == "overdue"
    assert second.status == "upcoming"

def test_payment_spills_into_next_installment(
    session, active_loan
):
    loan_id, user_id, installment_ids = active_loan

    record_payment(
        loan_id=loan_id,
        amount="1200.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=user_id,
    )

    first = session.get(Installment, installment_ids[0])
    second = session.get(Installment, installment_ids[1])

    assert first.amount_paid == Decimal("1000.00")
    assert first.status == "paid"
    assert second.amount_paid == Decimal("200.00")

    allocations = session.query(PaymentAllocation).all()
    assert len(allocations) == 2
    assert sum(
        (item.amount for item in allocations),
        Decimal("0.00"),
    ) == Decimal("1200.00")

def test_overpayment_is_rejected(session, active_loan):
    loan_id, user_id, _ = active_loan

    with pytest.raises(ValueError, match="exceeds the outstanding"):
        record_payment(
            loan_id=loan_id,
            amount="3000.01",
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=user_id,
        )

    assert session.query(Payment).count() == 0

def test_full_payment_completes_loan(session, active_loan):
    loan_id, user_id, installment_ids = active_loan

    record_payment(
        loan_id=loan_id,
        amount="3000.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=user_id,
    )

    loan = session.get(Loan, loan_id)

    assert loan.status == "completed"
    assert loan.completed_at is not None

    assert all(
        session.get(Installment, installment_id).status == "paid"
        for installment_id in installment_ids
    )

def test_other_user_cannot_record_payment(session, active_loan):
    loan_id, owner_user_id, installment_ids = active_loan

    unauthorized_user = User(
        email="unauthorized-payment@example.com",
        role="borrower",
    )
    unauthorized_user.set_password("test-password")
    db.session.add(unauthorized_user)
    db.session.commit()

    with pytest.raises(PermissionError, match="not authorized"):
        record_payment(
            loan_id=loan_id,
            amount="400.00",
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=unauthorized_user.id,
        )

    session.expire_all()

    loan = session.get(Loan, loan_id)
    assert loan.status == "active"

    for installment_id in installment_ids:
        installment = session.get(Installment, installment_id)
        assert installment.amount_paid == Decimal("0.00")

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0

def test_reversing_payment_restores_installment_balances(
    session, active_loan
):
    loan_id, owner_user_id, installment_ids = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="1200.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_user_id,
    )

    reversal = reverse_payment(
        payment_id=payment.id,
        reason="Payment recorded incorrectly.",
        reversed_by_user_id=owner_user_id,
        as_of=date(2026, 1, 10),
    )

    session.expire_all()

    first = session.get(Installment, installment_ids[0])
    second = session.get(Installment, installment_ids[1])

    assert first.amount_paid == Decimal("0.00")
    assert second.amount_paid == Decimal("0.00")

    assert first.status == "upcoming"
    assert second.status == "upcoming"

    # Original financial records must remain preserved.
    assert session.get(Payment, payment.id) is not None
    assert session.query(PaymentAllocation).count() == 2
    assert reversal.payment_id == payment.id

def test_payment_cannot_be_reversed_twice(
    session, active_loan
):
    loan_id, owner_user_id, _ = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_user_id,
    )

    reverse_payment(
        payment_id=payment.id,
        reason="Incorrect payment entry.",
        reversed_by_user_id=owner_user_id,
        as_of=date(2026, 1, 10),
    )

    with pytest.raises(ValueError, match="already been reversed"):
        reverse_payment(
            payment_id=payment.id,
            reason="Trying to reverse again.",
            reversed_by_user_id=owner_user_id,
            as_of=date(2026, 1, 10),
        )

    assert session.query(PaymentReversal).count() == 1

def test_reversal_requires_reason(session, active_loan):
    loan_id, owner_user_id, _ = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_user_id,
    )

    with pytest.raises(ValueError, match="reason is required"):
        reverse_payment(
            payment_id=payment.id,
            reason="   ",
            reversed_by_user_id=owner_user_id,
            as_of=date(2026, 1, 10),
        )

    assert session.query(PaymentReversal).count() == 0
    assert session.get(Payment, payment.id) is not None

def test_other_user_cannot_reverse_payment(
    session, active_loan
):
    loan_id, owner_user_id, installment_ids = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_user_id,
    )

    unauthorized_user = User(
        email="unauthorized-reversal@example.com",
        role="borrower",
    )
    unauthorized_user.set_password("test-password")
    session.add(unauthorized_user)
    session.commit()

    with pytest.raises(PermissionError, match="not authorized"):
        reverse_payment(
            payment_id=payment.id,
            reason="Unauthorized reversal attempt.",
            reversed_by_user_id=unauthorized_user.id,
            as_of=date(2026, 1, 10),
        )

    session.expire_all()

    assert session.query(PaymentReversal).count() == 0
    assert session.get(Payment, payment.id) is not None

    first = session.get(Installment, installment_ids[0])
    assert first.amount_paid == Decimal("400.00")

def test_reversing_final_payment_reopens_loan(
    session, active_loan
):
    loan_id, owner_user_id, installment_ids = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="3000.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=owner_user_id,
    )

    loan = session.get(Loan, loan_id)
    assert loan.status == "completed"
    assert loan.completed_at is not None

    reverse_payment(
        payment_id=payment.id,
        reason="Final payment was recorded incorrectly.",
        reversed_by_user_id=owner_user_id,
        as_of=date(2026, 1, 10),
    )

    session.expire_all()

    loan = session.get(Loan, loan_id)
    assert loan.status == "active"
    assert loan.completed_at is None

    for installment_id in installment_ids:
        installment = session.get(Installment, installment_id)
        assert installment.amount_paid == Decimal("0.00")
        assert installment.status == "upcoming"




@pytest.mark.parametrize(
    "amount",
    [
        "invalid",
        None,
        "NaN",
        "Infinity",
        "-Infinity",
        "0",
        "-100.00",
    ],
)
def test_invalid_payment_amount_is_rejected(
    session, active_loan, amount
):
    loan_id, user_id, installment_ids = active_loan

    with pytest.raises(ValueError):
        record_payment(
            loan_id=loan_id,
            amount=amount,
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=user_id,
        )

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0

    for installment_id in installment_ids:
        installment = session.get(Installment, installment_id)
        assert installment.amount_paid == Decimal("0.00")


@pytest.mark.parametrize(
    "amount",
    ["100.001", "0.001", "400.999"],
)
def test_excessive_payment_precision_is_rejected(
    session, active_loan, amount
):
    loan_id, user_id, _ = active_loan

    with pytest.raises(ValueError, match="two decimal places"):
        record_payment(
            loan_id=loan_id,
            amount=amount,
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=user_id,
        )

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0


def test_payment_above_maximum_amount_is_rejected(
    session, active_loan
):
    loan_id, user_id, _ = active_loan

    with pytest.raises(ValueError, match="maximum supported amount"):
        record_payment(
            loan_id=loan_id,
            amount="10000000000.00",
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=user_id,
        )

    assert session.query(Payment).count() == 0


def test_future_payment_date_is_rejected(
    session, active_loan
):
    loan_id, user_id, _ = active_loan

    with pytest.raises(ValueError, match="cannot be in the future"):
        record_payment(
            loan_id=loan_id,
            amount="400.00",
            payment_date=date(2026, 1, 21),
            recorded_by_user_id=user_id,
        )

    assert session.query(Payment).count() == 0
    assert session.query(PaymentAllocation).count() == 0


def test_payment_on_current_business_date_is_accepted(
    session, active_loan
):
    loan_id, user_id, _ = active_loan

    payment = record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 20),
        recorded_by_user_id=user_id,
    )

    assert payment.amount == Decimal("400.00")
    assert payment.payment_date == date(2026, 1, 20)


@pytest.mark.parametrize(
    "business_date, expected_status",
    [
        (date(2026, 1, 10), "upcoming"),
        (date(2026, 1, 15), "pending"),
        (date(2026, 1, 20), "overdue"),
    ],
)
def test_partial_payment_status_follows_business_date(
    session,
    active_loan,
    monkeypatch,
    business_date,
    expected_status,
):
    loan_id, user_id, installment_ids = active_loan

    monkeypatch.setattr(
        "app.services.payment_service.ph_today",
        lambda: business_date,
    )

    record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=user_id,
    )

    first = session.get(Installment, installment_ids[0])

    assert first.amount_paid == Decimal("400.00")
    assert first.status == expected_status

def test_partial_payment_does_not_complete_loan(
    session, active_loan
):
    loan_id, user_id, _ = active_loan

    record_payment(
        loan_id=loan_id,
        amount="400.00",
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=user_id,
    )

    loan = session.get(Loan, loan_id)

    assert loan.status == "active"
    assert loan.completed_at is None
