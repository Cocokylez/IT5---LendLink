from datetime import date
from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    DecimalField,
    IntegerField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    InputRequired,
    Length,
    NumberRange,
    Optional,
    StopValidation,
    ValidationError,
)


class LenderProfileForm(FlaskForm):
    name = StringField(
        "Lender name",
        validators=[DataRequired(), Length(max=150)],
    )
    description = TextAreaField(
        "Description",
        validators=[Optional()],
    )
    submit = SubmitField("Save profile")


def finite_number(form, field):
    """Reject NaN and Infinity before any range check runs."""
    if field.data is not None and not field.data.is_finite():
        raise StopValidation("Enter a valid number.")


def max_decimal_places(places):
    def check(form, field):
        if field.data is not None and field.data.as_tuple().exponent < -places:
            raise ValidationError(f"Use at most {places} decimal places.")

    return check


class ApproveLoanForm(FlaskForm):
    principal = DecimalField(
        "Approved principal",
        places=2,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0.01"),
                max=Decimal("9999999999.99"),
                message="Enter an amount greater than zero.",
            ),
            max_decimal_places(2),
        ],
    )
    monthly_interest_rate = DecimalField(
        "Monthly interest rate (%)",
        places=4,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0"),
                max=Decimal("100"),
                message="Enter a rate from 0 to 100.",
            ),
            max_decimal_places(4),
        ],
    )
    term_months = IntegerField(
        "Term (months)",
        validators=[
            InputRequired(),
            NumberRange(min=1, max=360, message="Enter 1 to 360 months."),
        ],
    )
    first_due_date = DateField(
        "First due date",
        validators=[InputRequired()],
    )
    submit = SubmitField("Approve application")

    def validate_first_due_date(self, field):
        if field.data is not None and field.data <= date.today():
            raise ValidationError("The first due date must be after today.")


class RejectLoanForm(FlaskForm):
    reason = TextAreaField(
        "Reason for rejection",
        validators=[
            DataRequired(message="Enter a reason for rejecting this application."),
            Length(max=1000, message="Use 1,000 characters or fewer."),
        ],
    )
    # Named "reject", not "submit": the approve form on the same page
    # already has a button with the id "submit".
    reject = SubmitField("Reject application")