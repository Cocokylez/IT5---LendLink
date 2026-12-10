
import re

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app import create_app
from app.extensions import db
from app.models import BorrowerProfile, Lender, User


REGISTER_URL = "/register/lender"
TEST_PASSWORD = "test-password"


class LenderRegistrationTestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def registration_app():
    app = create_app(LenderRegistrationTestConfig)

    with app.app_context():
        db.create_all()

    yield app

    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(registration_app):
    return registration_app.test_client()


def registration_data(**overrides):
    data = {
        "name": "Test Lending Business",
        "description": "A synthetic lending business.",
        "email": "lender@example.com",
        "password": TEST_PASSWORD,
        "confirm_password": TEST_PASSWORD,
    }
    data.update(overrides)
    return data


def csrf_token(client, path=REGISTER_URL):
    page = client.get(path).get_data(as_text=True)

    match = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"',
        page,
    )

    assert match is not None
    return match.group(1)


def post_registration(client, **overrides):
    data = registration_data(**overrides)
    data["csrf_token"] = csrf_token(client)

    return client.post(REGISTER_URL, data=data)


def record_counts(app):
    with app.app_context():
        return {
            "users": db.session.scalar(
                select(func.count(User.id))
            ),
            "lenders": db.session.scalar(
                select(func.count(Lender.id))
            ),
            "borrower_profiles": db.session.scalar(
                select(func.count(BorrowerProfile.id))
            ),
        }


def assert_no_records(app):
    assert record_counts(app) == {
        "users": 0,
        "lenders": 0,
        "borrower_profiles": 0,
    }


def make_user(app, role, email="existing@example.com"):
    with app.app_context():
        user = User(
            email=email,
            role=role,
            is_active=True,
        )
        user.set_password(TEST_PASSWORD)

        db.session.add(user)
        db.session.commit()

        return user.get_id()


def test_registration_page_renders(client):
    response = client.get(REGISTER_URL)

    assert response.status_code == 200
    assert b"Register a lending business" in response.data
    assert b"csrf_token" in response.data


def test_registration_creates_owner_and_pending_lender(
    registration_app,
    client,
):
    response = post_registration(
        client,
        name="  Test Lending Business  ",
        description="  Test description  ",
        email="  Lender@Example.COM  ",
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    with registration_app.app_context():
        user = db.session.execute(
            select(User)
        ).scalar_one()

        lender = db.session.execute(
            select(Lender)
        ).scalar_one()

        assert user.email == "lender@example.com"
        assert user.role == User.ROLE_OWNER
        assert user.is_active is True
        assert user.password_hash != TEST_PASSWORD
        assert user.check_password(TEST_PASSWORD)

        assert lender.name == "Test Lending Business"
        assert lender.description == "Test description"
        assert lender.status == Lender.STATUS_PENDING
        assert lender.owner_user_id == user.id

        assert lender.reviewed_at is None
        assert lender.reviewed_by_user_id is None
        assert lender.rejection_reason is None

        assert user.borrower_profile is None
        assert len(user.owned_lenders) == 1

    assert record_counts(registration_app) == {
        "users": 1,
        "lenders": 1,
        "borrower_profiles": 0,
    }


def test_registration_does_not_automatically_log_in(
    client,
):
    response = post_registration(client)

    assert response.status_code == 302

    with client.session_transaction() as session:
        assert session.get("_user_id") is None


@pytest.mark.parametrize("description", ["", "   "])
def test_optional_description_is_saved_as_none(
    registration_app,
    client,
    description,
):
    response = post_registration(
        client,
        description=description,
    )

    assert response.status_code == 302

    with registration_app.app_context():
        lender = db.session.execute(
            select(Lender)
        ).scalar_one()

        assert lender.description is None


def test_registration_without_description(
    registration_app,
    client,
):
    data = registration_data()
    del data["description"]

    data["csrf_token"] = csrf_token(client)

    response = client.post(REGISTER_URL, data=data)

    assert response.status_code == 302

    with registration_app.app_context():
        lender = db.session.execute(
            select(Lender)
        ).scalar_one()

        assert lender.description is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "A" * 151},
        {"description": "A" * 2001},
        {"email": ""},
        {"email": "not-an-email"},
        {"password": "", "confirm_password": ""},
        {"password": "A" * 7, "confirm_password": "A" * 7},
        {"password": "A" * 129, "confirm_password": "A" * 129},
        {"confirm_password": ""},
        {"confirm_password": "different-password"},
    ],
)
def test_invalid_registration_creates_no_records(
    registration_app,
    client,
    overrides,
):
    response = post_registration(client, **overrides)

    assert response.status_code == 200
    assert_no_records(registration_app)


@pytest.mark.parametrize("password_length", [8, 128])
def test_valid_password_length_boundaries(
    registration_app,
    client,
    password_length,
):
    password = "A" * password_length

    response = post_registration(
        client,
        password=password,
        confirm_password=password,
    )

    assert response.status_code == 302

    with registration_app.app_context():
        user = db.session.execute(
            select(User)
        ).scalar_one()

        assert user.check_password(password)


def test_valid_business_field_length_boundaries(
    registration_app,
    client,
):
    response = post_registration(
        client,
        name="A" * 150,
        description="B" * 2000,
    )

    assert response.status_code == 302

    with registration_app.app_context():
        lender = db.session.execute(
            select(Lender)
        ).scalar_one()

        assert len(lender.name) == 150
        assert len(lender.description) == 2000


@pytest.mark.parametrize(
    "role",
    [
        User.ROLE_BORROWER,
        User.ROLE_OWNER,
        User.ROLE_ADMIN,
    ],
)
def test_existing_email_is_rejected(
    registration_app,
    client,
    role,
):
    make_user(registration_app, role)

    response = post_registration(
        client,
        email="  EXISTING@Example.COM  ",
    )

    assert response.status_code == 200
    assert b"already exists" in response.data

    assert record_counts(registration_app) == {
        "users": 1,
        "lenders": 0,
        "borrower_profiles": 0,
    }

    with registration_app.app_context():
        user = db.session.execute(
            select(User)
        ).scalar_one()

        assert user.role == role
        assert user.check_password(TEST_PASSWORD)


def test_registration_ignores_privileged_fields(
    registration_app,
    client,
):
    response = post_registration(
        client,
        role="admin",
        status="approved",
        owner_user_id="999",
        reviewed_by_user_id="999",
        reviewed_at="2026-12-10",
        rejection_reason="Injected reason",
        is_active="false",
    )

    assert response.status_code == 302

    with registration_app.app_context():
        user = db.session.execute(
            select(User)
        ).scalar_one()

        lender = db.session.execute(
            select(Lender)
        ).scalar_one()

        assert user.role == User.ROLE_OWNER
        assert user.is_active is True
        assert lender.status == Lender.STATUS_PENDING
        assert lender.owner_user_id == user.id

        assert lender.reviewed_by_user_id is None
        assert lender.reviewed_at is None
        assert lender.rejection_reason is None


@pytest.mark.parametrize("token", [None, "invalid-token"])
def test_invalid_csrf_is_rejected(
    registration_app,
    client,
    token,
):
    data = registration_data()

    if token is not None:
        data["csrf_token"] = token

    response = client.post(REGISTER_URL, data=data)

    assert response.status_code == 400
    assert_no_records(registration_app)


@pytest.mark.parametrize(
    "role",
    [
        User.ROLE_BORROWER,
        User.ROLE_OWNER,
        User.ROLE_ADMIN,
    ],
)
def test_authenticated_user_cannot_register_again(
    registration_app,
    client,
    role,
):
    user_id = make_user(registration_app, role)
    token = csrf_token(client)

    with client.session_transaction() as session:
        session["_user_id"] = user_id
        session["_fresh"] = True

    get_response = client.get(REGISTER_URL)

    post_response = client.post(
        REGISTER_URL,
        data={
            **registration_data(),
            "csrf_token": token,
        },
    )

    assert get_response.status_code == 302
    assert post_response.status_code == 302

    assert record_counts(registration_app) == {
        "users": 1,
        "lenders": 0,
        "borrower_profiles": 0,
    }


def test_failed_transaction_leaves_no_orphan_owner(
    registration_app,
    client,
    monkeypatch,
):
    def fail_commit():
        db.session.flush()

        raise SQLAlchemyError(
            "Simulated registration transaction failure"
        )

    monkeypatch.setattr(
        db.session,
        "commit",
        fail_commit,
    )

    response = post_registration(client)

    assert response.status_code == 200
    assert b"Registration could not be completed" in response.data

    assert_no_records(registration_app)


def test_simultaneous_duplicate_registration_is_handled(
    registration_app,
    client,
    monkeypatch,
):
    original = User.set_password

    def create_competitor_first(user, password):
        competitor = User(
            email=user.email,
            role=User.ROLE_BORROWER,
        )

        original(competitor, password)

        db.session.add(competitor)
        db.session.commit()

        original(user, password)

    monkeypatch.setattr(
        User,
        "set_password",
        create_competitor_first,
    )

    response = post_registration(client)

    assert response.status_code == 200
    assert b"already exists" in response.data

    assert record_counts(registration_app) == {
        "users": 1,
        "lenders": 0,
        "borrower_profiles": 0,
    }

    with registration_app.app_context():
        user = db.session.execute(
            select(User)
        ).scalar_one()

        assert user.role == User.ROLE_BORROWER
