
from flask_wtf import FlaskForm
from wtforms import SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length

from app.services.lender_review_service import (
    MAX_REJECTION_REASON_LENGTH,
)


def strip_text(value):
    return value.strip() if isinstance(value, str) else value


class ApproveLenderForm(FlaskForm):
    approve = SubmitField("Approve lender")


class RejectLenderForm(FlaskForm):
    reason = TextAreaField(
        "Reason for rejection",
        filters=[strip_text],
        validators=[
            DataRequired(
                message="Enter a reason for rejecting this lender."
            ),
            Length(
                max=MAX_REJECTION_REASON_LENGTH,
                message="Use 1,000 characters or fewer.",
            ),
        ],
    )

    reject = SubmitField("Reject lender")
