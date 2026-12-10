
from flask_wtf import FlaskForm
from wtforms import (
    EmailField,
    PasswordField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    Optional,
)


def strip_text(value):
    return value.strip() if value else value


def normalize_email(value):
    return value.strip().lower() if value else value


class LoginForm(FlaskForm):
    email = EmailField(
        "Email",
        filters=[normalize_email],
        validators=[DataRequired(), Email(), Length(max=255)],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(max=128)],
    )
    submit = SubmitField("Log In")


class RegistrationForm(FlaskForm):
    first_name = StringField(
        "First Name",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=100)],
    )
    last_name = StringField(
        "Last Name",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=100)],
    )
    email = EmailField(
        "Email",
        filters=[normalize_email],
        validators=[DataRequired(), Email(), Length(max=255)],
    )
    phone = StringField(
        "Phone",
        filters=[strip_text],
        validators=[Length(max=30)],
    )
    address = StringField(
        "Address",
        filters=[strip_text],
        validators=[Length(max=255)],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128)],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Create Account")


class LenderRegistrationForm(FlaskForm):
    name = StringField(
        "Lending Business Name",
        filters=[strip_text],
        validators=[DataRequired(), Length(max=150)],
    )
    description = TextAreaField(
        "Business Description",
        filters=[strip_text],
        validators=[Optional(), Length(max=2000)],
    )
    email = EmailField(
        "Owner Email",
        filters=[normalize_email],
        validators=[DataRequired(), Email(), Length(max=255)],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(), Length(min=8, max=128)],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(),
            EqualTo("password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Submit Registration")
