
import pytest
from datetime import date
from decimal import Decimal

from app import create_app
from app.extensions import db
from app.models import (
    User,
    Lender,
    BorrowerProfile,
    Loan,
    Installment,
)


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def app():
    app = create_app(TestConfig)

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def session(app):
    return db.session


@pytest.fixture
def active_loan(session):
    owner = User(email="owner@example.com", role=User.ROLE_OWNER)
    owner.set_password("test-password")

    borrower_user = User(
        email="borrower@example.com",
        role="borrower",
    )
    borrower_user.set_password("test-password")

    session.add_all([owner, borrower_user])
    session.flush()

    lender = Lender(
        name="Test Lender",
        status="approved",
        owner_user_id=owner.id,
    )
    session.add(lender)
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
    )
    session.add(loan)
    session.flush()

    due_dates = [
        date(2026, 1, 15),
        date(2026, 2, 15),
        date(2026, 3, 15),
    ]

    for number, due_date in enumerate(due_dates, start=1):
        session.add(
            Installment(
                loan_id=loan.id,
                installment_number=number,
                due_date=due_date,
                amount_due=Decimal("1000.00"),
                amount_paid=Decimal("0.00"),
                status="upcoming",
            )
        )

    session.commit()

    return {
        "loan_id": loan.id,
        "owner_user_id": owner.id,
        "installment_ids": [
            item.id for item in loan.installments
        ],
    }

@pytest.fixture
def pending_loan(session, active_loan):
    active = session.get(Loan, active_loan["loan_id"])

    loan = Loan(
        borrower_profile_id=active.borrower_profile_id,
        lender_id=active.lender_id,
        principal=Decimal("10000.00"),
        monthly_interest_rate=Decimal("2.0000"),
        term_months=6,
        status="pending",
    )

    session.add(loan)
    session.commit()

    return loan.id
