
from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import DecimalField, IntegerField, SubmitField
from wtforms.validators import (
    InputRequired,
    NumberRange,
    StopValidation,
    ValidationError,
)

from app.services.loan_limits import MAX_AMOUNT, MAX_TERM


def finite_number(form, field):
    """Reject NaN and Infinity."""
    if field.data is not None and not field.data.is_finite():
        raise StopValidation("Enter a valid number.")


def max_decimal_places(places):
    def check(form, field):
        if (
            field.data is not None
            and field.data.as_tuple().exponent < -places
        ):
            raise ValidationError(
                f"Use at most {places} decimal places."
            )

    return check


class LoanApplicationForm(FlaskForm):
    requested_amount = DecimalField(
        "Requested loan amount",
        places=2,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0.01"),
                max=MAX_AMOUNT,
                message="Enter a valid loan amount.",
            ),
            max_decimal_places(2),
        ],
    )

    term_months = IntegerField(
        "Repayment term (months)",
        validators=[
            InputRequired(),
            NumberRange(
                min=1,
                max=MAX_TERM,
                message=f"Enter a term between 1 and {MAX_TERM} months.",
            ),
        ],
    )

    submit = SubmitField("Preview Loan Repayment")
