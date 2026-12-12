import sqlite3
from datetime import date
from decimal import Decimal
from hashlib import sha256
from secrets import token_urlsafe

import pytest
from pymysql.err import IntegrityError as MySQLIntegrityError
from sqlalchemy.exc import IntegrityError

from app.models import Installment, Payment, PaymentAllocation
from app.services import payment_service
from app.services.payment_service import (
    DuplicatePaymentError,
    record_payment,
)

# The test loan (tests/conftest.py) has 3 installments of 1,000.00.


def pay(active_loan, token=None, amount="400.00"):
    return record_payment(
        loan_id=active_loan["loan_id"],
        amount=amount,
        payment_date=date(2026, 1, 10),
        recorded_by_user_id=active_loan["owner_user_id"],
        submission_token=token,
    )


def first_installment(session, active_loan):
    session.expire_all()
    return session.get(Installment, active_loan["installment_ids"][0])


def test_submission_key_is_saved_on_the_payment(active_loan):
    token = token_urlsafe(32)

    payment = pay(active_loan, token)

    expected = sha256(
        f"{active_loan['loan_id']}:{token}".encode("utf-8")
    ).hexdigest()

    assert payment.submission_key == expected
    assert len(payment.submission_key) == 64


def test_same_token_records_and_allocates_the_payment_once(
    session, active_loan
):
    token = token_urlsafe(32)
    pay(active_loan, token)

    with pytest.raises(
        DuplicatePaymentError, match="already been recorded"
    ):
        pay(active_loan, token)

    assert session.query(Payment).count() == 1
    assert session.query(PaymentAllocation).count() == 1
    assert (
        first_installment(session, active_loan).amount_paid
        == Decimal("400.00")
    )


def test_two_payments_of_the_same_amount_are_both_recorded(
    session, active_loan
):
    pay(active_loan, token_urlsafe(32))
    pay(active_loan, token_urlsafe(32))

    assert session.query(Payment).count() == 2
    assert (
        first_installment(session, active_loan).amount_paid
        == Decimal("800.00")
    )


def test_payments_without_a_token_still_work(active_loan):
    first = pay(active_loan)
    second = pay(active_loan)

    assert first.id != second.id
    assert first.submission_key is None
    assert second.submission_key is None


@pytest.mark.parametrize("token", ["", "   ", "x" * 129, 12345])
def test_invalid_token_records_nothing(session, active_loan, token):
    with pytest.raises(
        ValueError, match="Invalid payment submission identifier"
    ):
        pay(active_loan, token)

    assert session.query(Payment).count() == 0


def test_database_refuses_a_repeated_submission_key(session, active_loan):
    key = pay(active_loan, token_urlsafe(32)).submission_key

    session.add(
        Payment(
            loan_id=active_loan["loan_id"],
            amount=Decimal("400.00"),
            payment_date=date(2026, 1, 10),
            recorded_by_user_id=active_loan["owner_user_id"],
            submission_key=key,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()

    session.rollback()

    assert session.query(Payment).filter_by(submission_key=key).count() == 1


def test_copy_arriving_at_the_same_time_is_still_stopped(
    session, active_loan, monkeypatch
):
    # The second copy checks before the first one is saved, so it finds
    # nothing. The unique key in the database has to stop it.
    token = token_urlsafe(32)
    pay(active_loan, token)

    monkeypatch.setattr(
        payment_service, "payment_already_recorded", lambda key: False
    )

    with pytest.raises(DuplicatePaymentError) as error:
        pay(active_loan, token)

    assert isinstance(error.value.__cause__, IntegrityError)
    assert session.query(Payment).count() == 1
    assert session.query(PaymentAllocation).count() == 1
    assert (
        first_installment(session, active_loan).amount_paid
        == Decimal("400.00")
    )


@pytest.mark.parametrize("amount", ["2000.00", "3000.00"])
def test_retry_detects_payment_missing_from_snapshot(
    session, active_loan, monkeypatch, amount
):
    token = token_urlsafe(32)
    pay(active_loan, token, amount)
    lookup = payment_service.payment_already_recorded
    monkeypatch.setattr(
        payment_service,
        "payment_already_recorded",
        lambda key, *, current=False: current and lookup(key, current=True),
    )

    with pytest.raises(DuplicatePaymentError):
        pay(active_loan, token, amount)

    assert session.query(Payment).one().amount == Decimal(amount)


@pytest.mark.parametrize(
    "original, expected",
    [
        (
            MySQLIntegrityError(
                1062,
                "Duplicate entry 'abc' for key "
                "'payments.uq_payments_submission_key'",
            ),
            True,
        ),
        (
            MySQLIntegrityError(
                1062,
                "Duplicate entry 'abc' for key 'uq_payments_submission_key'",
            ),
            True,
        ),
        (
            MySQLIntegrityError(
                1062,
                "Duplicate entry '1-1' for key 'payments.uq_payments_id_loan'",
            ),
            False,
        ),
        (
            MySQLIntegrityError(
                1452,
                "Cannot add or update a child row: "
                "a foreign key constraint fails",
            ),
            False,
        ),
        (sqlite3.IntegrityError("FOREIGN KEY constraint failed"), False),
    ],
)
def test_only_the_submission_key_counts_as_a_duplicate(original, expected):
    error = IntegrityError("INSERT INTO payments", {}, original)

    assert payment_service._is_duplicate_payment_error(error) is expected
