
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from app.extensions import db
from app.models import Lender, LoanOffering
from app.services.authorization_service import require_lender_access
from app.services.loan_calculator import calculate_loan
from app.services.loan_limits import (
    MAX_AMOUNT,
    MAX_RATE,
    MAX_TERM,
)


def _validate_decimal(value, label, minimum, maximum, precision):
    """Validate a decimal value against database limits."""

    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{label} must be a valid number.")

    if not number.is_finite():
        raise ValueError(f"{label} must be a finite number.")

    if number < minimum or number > maximum:
        raise ValueError(
            f"{label} must be between {minimum} and {maximum}."
        )

    rounded = number.quantize(precision)

    if number != rounded:
        raise ValueError(
            f"{label} has too many decimal places."
        )

    return rounded


def _validate_term(value, label):
    """Validate a whole-number repayment term."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be a whole number.")

    if value < 1 or value > MAX_TERM:
        raise ValueError(
            f"{label} must be between 1 and {MAX_TERM} months."
        )

    return value


def _validate_offering_data(
    name,
    description,
    minimum_amount,
    maximum_amount,
    monthly_interest_rate,
    minimum_term_months,
    maximum_term_months,
):
    """Validate and normalize loan offering details."""

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Offering name is required.")

    name = name.strip()

    if len(name) > 150:
        raise ValueError(
            "Offering name cannot exceed 150 characters."
        )

    if description is not None:
        if not isinstance(description, str):
            raise ValueError("Description must be text.")

        description = description.strip() or None

        if (
            description is not None
            and len(description.encode("utf-8")) > 65535
        ):
            raise ValueError("Description is too long.")

    minimum_amount = _validate_decimal(
        minimum_amount,
        "Minimum amount",
        Decimal("0.01"),
        MAX_AMOUNT,
        Decimal("0.01"),
    )

    maximum_amount = _validate_decimal(
        maximum_amount,
        "Maximum amount",
        Decimal("0.01"),
        MAX_AMOUNT,
        Decimal("0.01"),
    )

    monthly_interest_rate = _validate_decimal(
        monthly_interest_rate,
        "Monthly interest rate",
        Decimal("0"),
        MAX_RATE,
        Decimal("0.0001"),
    )

    minimum_term_months = _validate_term(
        minimum_term_months,
        "Minimum repayment term",
    )

    maximum_term_months = _validate_term(
        maximum_term_months,
        "Maximum repayment term",
    )

    if maximum_amount < minimum_amount:
        raise ValueError(
            "Maximum amount cannot be below minimum amount."
        )

    if maximum_term_months < minimum_term_months:
        raise ValueError(
            "Maximum repayment term cannot be below minimum term."
        )

    # Validate financial calculations at the offering boundaries.
    for term in range(
        minimum_term_months,
        maximum_term_months + 1,
    ):
        calculate_loan(
            principal=minimum_amount,
            monthly_interest_rate=monthly_interest_rate,
            term_months=term,
        )

        calculate_loan(
            principal=maximum_amount,
            monthly_interest_rate=monthly_interest_rate,
            term_months=term,
        )

    return {
        "name": name,
        "description": description,
        "minimum_amount": minimum_amount,
        "maximum_amount": maximum_amount,
        "monthly_interest_rate": monthly_interest_rate,
        "minimum_term_months": minimum_term_months,
        "maximum_term_months": maximum_term_months,
    }


def create_loan_offering(
    lender_id: int,
    actor_user_id: int,
    name,
    description,
    minimum_amount,
    maximum_amount,
    monthly_interest_rate,
    minimum_term_months: int,
    maximum_term_months: int,
) -> LoanOffering:
    """Create a loan offering for an authorized lender owner."""

    try:
        require_lender_access(actor_user_id, lender_id)

        data = _validate_offering_data(
            name,
            description,
            minimum_amount,
            maximum_amount,
            monthly_interest_rate,
            minimum_term_months,
            maximum_term_months,
        )

        offering = LoanOffering(
            lender_id=lender_id,
            is_active=True,
            **data,
        )

        db.session.add(offering)
        db.session.commit()

        return offering

    except Exception:
        db.session.rollback()
        raise


def update_loan_offering(
    offering_id: int,
    actor_user_id: int,
    name,
    description,
    minimum_amount,
    maximum_amount,
    monthly_interest_rate,
    minimum_term_months: int,
    maximum_term_months: int,
) -> LoanOffering:
    """Update an existing loan offering."""

    try:
        offering = db.session.execute(
            select(LoanOffering)
            .where(LoanOffering.id == offering_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        if offering is None:
            raise ValueError("Loan offering not found.")

        require_lender_access(
            actor_user_id,
            offering.lender_id,
        )

        data = _validate_offering_data(
            name,
            description,
            minimum_amount,
            maximum_amount,
            monthly_interest_rate,
            minimum_term_months,
            maximum_term_months,
        )

        for field, value in data.items():
            setattr(offering, field, value)

        db.session.commit()

        return offering

    except Exception:
        db.session.rollback()
        raise


def set_loan_offering_status(
    offering_id: int,
    actor_user_id: int,
    is_active: bool,
) -> LoanOffering:
    """Activate or deactivate a loan offering."""

    try:
        if not isinstance(is_active, bool):
            raise ValueError("Offering status must be a boolean.")

        offering = db.session.execute(
            select(LoanOffering)
            .where(LoanOffering.id == offering_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        if offering is None:
            raise ValueError("Loan offering not found.")

        require_lender_access(
            actor_user_id,
            offering.lender_id,
        )

        offering.is_active = is_active

        db.session.commit()

        return offering

    except Exception:
        db.session.rollback()
        raise


def get_available_loan_offerings(
    lender_id: int | None = None,
) -> list[LoanOffering]:
    """Retrieve active offerings from approved lenders."""

    statement = (
        select(LoanOffering)
        .join(Lender, LoanOffering.lender_id == Lender.id)
        .where(
            LoanOffering.is_active.is_(True),
            Lender.status == Lender.STATUS_APPROVED,
        )
    )

    if lender_id is not None:
        statement = statement.where(
            LoanOffering.lender_id == lender_id
        )

    statement = statement.order_by(
        Lender.name,
        LoanOffering.name,
        LoanOffering.id,
    )

    return list(
        db.session.execute(statement).scalars().all()
    )


def validate_loan_application(
    offering_id: int,
    requested_amount,
    term_months: int,
) -> LoanOffering:
    """Validate a borrower's requested loan against an offering."""

    offering = db.session.execute(
        select(LoanOffering)
        .join(Lender, LoanOffering.lender_id == Lender.id)
        .where(
            LoanOffering.id == offering_id,
            LoanOffering.is_active.is_(True),
            Lender.status == Lender.STATUS_APPROVED,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()

    if offering is None:
        raise ValueError(
            "This loan offering is no longer available."
        )

    amount = _validate_decimal(
        requested_amount,
        "Requested loan amount",
        Decimal("0.01"),
        MAX_AMOUNT,
        Decimal("0.01"),
    )

    term = _validate_term(
        term_months,
        "Requested repayment term",
    )

    if not (
        offering.minimum_amount
        <= amount
        <= offering.maximum_amount
    ):
        raise ValueError(
            "Requested amount is outside the offering limits."
        )

    if not (
        offering.minimum_term_months
        <= term
        <= offering.maximum_term_months
    ):
        raise ValueError(
            "Requested repayment term is outside the offering limits."
        )

    # Ensure the requested terms produce valid installments.
    calculate_loan(
        principal=amount,
        monthly_interest_rate=offering.monthly_interest_rate,
        term_months=term,
    )
    return offering