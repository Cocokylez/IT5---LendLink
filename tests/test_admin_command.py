
import pytest
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import User


class AdminTestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def admin_app():
    app = create_app(AdminTestConfig)

    with app.app_context():
        db.create_all()

    yield app

    with app.app_context():
        db.drop_all()


def run_create_admin(app, email, password="admin-password"):
    return app.test_cli_runner().invoke(
        args=["create-admin", "--email", email],
        input=f"{password}\n{password}\n",
    )


def all_users(app):
    with app.app_context():
        return db.session.execute(select(User)).scalars().all()


def test_create_admin(admin_app):
    result = run_create_admin(
        admin_app,
        "Admin@Example.com",
    )

    assert result.exit_code == 0, result.output
    assert "admin-password" not in result.output

    [user] = all_users(admin_app)

    assert user.email == "admin@example.com"
    assert user.role == User.ROLE_ADMIN
    assert user.is_active is True
    assert user.check_password("admin-password")
    assert user.password_hash != "admin-password"


@pytest.mark.parametrize(
    "role",
    [
        User.ROLE_BORROWER,
        User.ROLE_OWNER,
        User.ROLE_ADMIN,
    ],
)
def test_existing_account_is_not_modified(admin_app, role):
    with admin_app.app_context():
        user = User(
            email="member@example.com",
            role=role,
        )
        user.set_password("original-password")
        db.session.add(user)
        db.session.commit()

    result = run_create_admin(
        admin_app,
        "Member@Example.com",
    )

    assert result.exit_code != 0
    assert "already exists" in result.output

    [user] = all_users(admin_app)

    assert user.role == role
    assert user.check_password("original-password")
    assert not user.check_password("admin-password")


@pytest.mark.parametrize(
    "email, password",
    [
        ("not-an-email", "admin-password"),
        ("admin@example.com", "short"),
        ("admin@example.com", "a" * 129),
    ],
)
def test_invalid_admin_details_are_rejected(
    admin_app,
    email,
    password,
):
    result = run_create_admin(
        admin_app,
        email,
        password,
    )

    assert result.exit_code != 0
    assert all_users(admin_app) == []


@pytest.mark.parametrize("password_length", [8, 128])
def test_valid_password_boundaries(admin_app, password_length):
    password = "a" * password_length

    result = run_create_admin(
        admin_app,
        "admin@example.com",
        password,
    )

    assert result.exit_code == 0, result.output

    [user] = all_users(admin_app)

    assert user.role == User.ROLE_ADMIN
    assert user.check_password(password)


def test_mismatched_passwords_do_not_create_admin(admin_app):
    result = admin_app.test_cli_runner().invoke(
        args=[
            "create-admin",
            "--email",
            "admin@example.com",
        ],
        input="admin-password\nwrong-password\n",
    )

    assert result.exit_code != 0
    assert all_users(admin_app) == []


def test_admin_has_no_borrower_or_lender_profile(admin_app):
    result = run_create_admin(
        admin_app,
        "admin@example.com",
    )

    assert result.exit_code == 0, result.output

    with admin_app.app_context():
        user = db.session.execute(
            select(User).where(
                User.email == "admin@example.com"
            )
        ).scalar_one()

        assert user.borrower_profile is None
        assert user.owned_lenders == []
