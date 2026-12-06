
from decimal import Decimal

from flask_wtf import FlaskForm
from wtforms import DateField, DecimalField, StringField, SubmitField, TextAreaField
from wtforms.validators import (
    InputRequired,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

from app.lender.forms import finite_number, max_decimal_places
from app.services.datetime_utils import ph_today
from app.services.loan_limits import MAX_AMOUNT


class RecordPaymentForm(FlaskForm):
    amount = DecimalField(
        "Payment amount",
        places=2,
        validators=[
            InputRequired(),
            finite_number,
            NumberRange(
                min=Decimal("0.01"),
                max=MAX_AMOUNT,
                message=(
                    f"Enter a payment amount between "
                    f"0.01 and {MAX_AMOUNT:,.2f}."
                ),
            ),
            max_decimal_places(2),
        ],
    )

    payment_date = DateField(
        "Payment date",
        validators=[InputRequired()],
    )

    reference_number = StringField(
        "Reference number (optional)",
        validators=[
            Optional(),
            Length(max=100, message="Use 100 characters or fewer."),
        ],
    )

    notes = TextAreaField(
        "Notes (optional)",
        validators=[Optional(), Length(max=2000)],
    )

    submit = SubmitField("Record payment")

    def validate_payment_date(self, field):
        if field.data is not None and field.data > ph_today():
            raise ValidationError("Payment date cannot be in the future.")
