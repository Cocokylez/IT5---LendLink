import pytest
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import User


class OwnerTestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def owner_app():
    app = create_app(OwnerTestConfig)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.drop_all()


def run_create_owner(app, email, password="owner-password"):
    return app.test_cli_runner().invoke(
        args=["create-owner", "--email", email],
        input=f"{password}\n{password}\n",
    )


def all_users(app):
    with app.app_context():
        return db.session.execute(select(User)).scalars().all()


def test_create_owner(owner_app):
    result = run_create_owner(owner_app, "Owner@Example.com")

    assert result.exit_code == 0, result.output
    assert "owner-password" not in result.output
    [user] = all_users(owner_app)
    assert user.email == "owner@example.com"
    assert user.role == User.ROLE_OWNER
    assert user.check_password("owner-password")


def test_existing_borrower_is_not_promoted(owner_app):
    with owner_app.app_context():
        user = User(email="member@example.com", role=User.ROLE_BORROWER)
        user.set_password("test-password")
        db.session.add(user)
        db.session.commit()

    result = run_create_owner(owner_app, "member@example.com")

    assert result.exit_code != 0
    [user] = all_users(owner_app)
    assert user.role == User.ROLE_BORROWER


@pytest.mark.parametrize(
    "email, password",
    [
        ("not-an-email", "owner-password"),
        ("owner@example.com", "short"),
    ],
)
def test_invalid_owner_details_are_rejected(owner_app, email, password):
    result = run_create_owner(owner_app, email, password)

    assert result.exit_code != 0
    assert all_users(owner_app) == []
