
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import (
    DateField,
    DateTimeLocalField,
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

from app.services.loan_limits import MAX_AMOUNT, MAX_RATE, MAX_TERM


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
           NumberRange(min=1, max=MAX_TERM, message=f"Enter 1 to {MAX_TERM} months."),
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


# The Philippines has one time zone and no daylight saving time.
PH_TIME = timezone(timedelta(hours=8))


def ph_now():
    """The current Philippine time to the minute, the way the form shows it."""
    return datetime.now(PH_TIME).replace(second=0, microsecond=0, tzinfo=None)


class DisburseLoanForm(FlaskForm):
    amount = DecimalField(
        "Amount released",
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
    disbursed_at = DateTimeLocalField(
        "Released on (Philippine time)",
        format=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"],
        validators=[InputRequired()],
    )
    reference_number = StringField(
        "Reference number (optional)",
        validators=[Optional(), Length(max=100)],
    )
    disburse = SubmitField("Record disbursement")

    def validate_disbursed_at(self, field):
        if field.data is not None and field.data > ph_now() + timedelta(minutes=5):
            raise ValidationError("The release time can't be in the future.")


class LoanOfferingForm(FlaskForm):
    name = StringField(
        "Offering name",
        validators=[
            DataRequired(message="Enter an offering name."),
            Length(max=150),
        ],
    )

    description = TextAreaField(
        "Description",
        validators=[Optional()],
    )

    minimum_amount = DecimalField(
        "Minimum loan amount",
        places=2,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0.01"),
                max=MAX_AMOUNT,
            ),
            max_decimal_places(2),
        ],
    )

    maximum_amount = DecimalField(
        "Maximum loan amount",
        places=2,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0.01"),
                max=MAX_AMOUNT,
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
                max=MAX_RATE,
            ),
            max_decimal_places(4),
        ],
    )

    minimum_term_months = IntegerField(
        "Minimum repayment term (months)",
        validators=[
            InputRequired(),
            NumberRange(min=1, max=MAX_TERM),
        ],
    )

    maximum_term_months = IntegerField(
        "Maximum repayment term (months)",
        validators=[
            InputRequired(),
            NumberRange(min=1, max=MAX_TERM),
        ],
    )

    submit = SubmitField("Save loan offering")

    def validate_description(self, field):
        description = (field.data or "").strip()

        if len(description.encode("utf-8")) > 65535:
            raise ValidationError("The description is too long.")

    def validate_maximum_amount(self, field):
        minimum = self.minimum_amount.data
        maximum = field.data

        if (
            minimum is not None
            and maximum is not None
            and minimum.is_finite()
            and maximum.is_finite()
            and maximum < minimum
        ):
            raise ValidationError(
                "Maximum amount cannot be below minimum amount."
            )

    def validate_maximum_term_months(self, field):
        minimum = self.minimum_term_months.data
        maximum = field.data

        if (
            minimum is not None
            and maximum is not None
            and maximum < minimum
        ):
            raise ValidationError(
                "Maximum repayment term cannot be below minimum term."
            )


class LoanOfferingStatusForm(FlaskForm):
    submit = SubmitField("Update status")
