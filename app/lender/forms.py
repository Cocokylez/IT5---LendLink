from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, Optional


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
