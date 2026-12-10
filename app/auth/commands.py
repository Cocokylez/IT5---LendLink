
import click
from email_validator import EmailNotValidError, validate_email
from flask.cli import with_appcontext
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth.forms import normalize_email
from app.extensions import db
from app.models import User


@click.command("create-owner")
@click.option("--email", prompt="Owner email")
@with_appcontext
def create_owner(email):
    """Create a lender owner account."""
    email = normalize_email(email)

    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise click.ClickException("Invalid email address.")

    existing_user = db.session.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()

    if existing_user is not None:
        raise click.ClickException(
            "An account with this email already exists. No changes were made."
        )

    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)

    if not 8 <= len(password) <= 128:
        raise click.ClickException("Password must be 8 to 128 characters.")

    user = User(email=email, role=User.ROLE_OWNER)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    click.echo(f"Owner account created: {email}")


@click.command("create-admin")
@click.option("--email", prompt="Administrator email")
@with_appcontext
def create_admin(email):
    """Create a platform administrator account."""
    email = normalize_email(email)

    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise click.ClickException("Invalid email address.")

    existing_user = db.session.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()

    if existing_user is not None:
        raise click.ClickException(
            "An account with this email already exists. No changes were made."
        )

    password = click.prompt(
        "Password",
        hide_input=True,
        confirmation_prompt=True,
    )

    if not 8 <= len(password) <= 128:
        raise click.ClickException("Password must be 8 to 128 characters.")

    user = User(
        email=email,
        role=User.ROLE_ADMIN,
        is_active=True,
    )
    user.set_password(password)

    try:
        db.session.add(user)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise click.ClickException(
            "Administrator account could not be created. No changes were made."
        )

    click.echo(f"Administrator account created: {email}")
