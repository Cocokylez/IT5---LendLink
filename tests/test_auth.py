import re

import pytest
from sqlalchemy import func, select

from app import create_app
from app.extensions import db
from app.models import User


class AuthTestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def auth_app():
    app = create_app(AuthTestConfig)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.drop_all()


@pytest.fixture
def client(auth_app):
    return auth_app.test_client()


def make_user(app, email="member@example.com", active=True):
    with app.app_context():
        user = User(email=email, role=User.ROLE_BORROWER, is_active=active)
        user.set_password("test-password")
        db.session.add(user)
        db.session.commit()
        return user.get_id()


def user_count(app):
    with app.app_context():
        return db.session.scalar(select(func.count(User.id)))


def csrf_token(client, path):
    page = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page).group(1)


def post_form(client, path, data):
    return client.post(path, data={**data, "csrf_token": csrf_token(client, path)})


def logged_in_user_id(client):
    with client.session_transaction() as session:
        return session.get("_user_id")


def force_login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id


def registration_data(**overrides):
    data = {
        "first_name": "Test",
        "last_name": "Borrower",
        "email": "new@example.com",
        "phone": "",
        "address": "",
        "password": "test-password",
        "confirm_password": "test-password",
    }
    data.update(overrides)
    return data


def test_registration_creates_borrower(auth_app, client):
    response = post_form(
        client, "/register", registration_data(email="New@Example.COM")
    )

    assert response.status_code == 302
    with auth_app.app_context():
        user = db.session.execute(select(User)).scalar_one()
        assert user.email == "new@example.com"
        assert user.role == User.ROLE_BORROWER
        assert user.password_hash != "test-password"
        assert user.check_password("test-password")
        assert user.borrower_profile.first_name == "Test"


def test_registration_ignores_submitted_role(auth_app, client):
    post_form(client, "/register", registration_data(role="owner"))

    with auth_app.app_context():
        user = db.session.execute(select(User)).scalar_one()
        assert user.role == User.ROLE_BORROWER


def test_duplicate_email_is_rejected(auth_app, client):
    make_user(auth_app)

    response = post_form(
        client, "/register", registration_data(email="MEMBER@example.com")
    )

    assert response.status_code == 200
    assert b"already exists" in response.data
    assert user_count(auth_app) == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"email": "not-an-email"},
        {"password": "short", "confirm_password": "short"},
        {"confirm_password": "different-password"},
    ],
)
def test_invalid_registration_is_rejected(auth_app, client, overrides):
    response = post_form(client, "/register", registration_data(**overrides))

    assert response.status_code == 200
    assert user_count(auth_app) == 0


def test_registration_without_csrf_token_is_rejected(auth_app, client):
    response = client.post("/register", data=registration_data())

    assert response.status_code == 400
    assert user_count(auth_app) == 0


def test_login_succeeds(auth_app, client):
    user_id = make_user(auth_app)

    response = post_form(
        client,
        "/login",
        {"email": "Member@Example.com", "password": "test-password"},
    )

    assert response.status_code == 302
    assert logged_in_user_id(client) == user_id


@pytest.mark.parametrize(
    "email, password",
    [
        ("member@example.com", "wrong-password"),
        ("unknown@example.com", "test-password"),
    ],
)
def test_invalid_credentials_are_rejected(auth_app, client, email, password):
    make_user(auth_app)

    response = post_form(client, "/login", {"email": email, "password": password})

    assert b"Invalid email or password." in response.data
    assert logged_in_user_id(client) is None


def test_inactive_account_cannot_log_in(auth_app, client):
    make_user(auth_app, active=False)

    response = post_form(
        client,
        "/login",
        {"email": "member@example.com", "password": "test-password"},
    )

    assert b"This account is inactive" in response.data
    assert logged_in_user_id(client) is None


def test_home_page_renders_when_logged_in(auth_app, client):
    force_login(client, make_user(auth_app))

    response = client.get("/")

    assert response.status_code == 200
    assert b"Log out" in response.data


def test_logout_requires_post(client):
    assert client.get("/logout").status_code == 405


def test_logout_without_csrf_token_is_rejected(auth_app, client):
    user_id = make_user(auth_app)
    force_login(client, user_id)

    assert client.post("/logout").status_code == 400
    assert logged_in_user_id(client) == user_id


def test_logout_with_csrf_token_succeeds(auth_app, client):
    force_login(client, make_user(auth_app))

    response = client.post("/logout", data={"csrf_token": csrf_token(client, "/")})

    assert response.status_code == 302
    assert logged_in_user_id(client) is None

def test_registration_without_optional_fields(auth_app, client):
    data = registration_data()
    del data["phone"]
    del data["address"]

    response = post_form(client, "/register", data)

    assert response.status_code == 302
    assert user_count(auth_app) == 1


def test_whitespace_only_name_is_rejected(auth_app, client):
    response = post_form(client, "/register", registration_data(first_name="   "))

    assert response.status_code == 200
    assert user_count(auth_app) == 0


def test_email_spaces_and_capitals_are_normalized(auth_app, client):
    post_form(client, "/register", registration_data(email="  New@Example.COM  "))

    with auth_app.app_context():
        user = db.session.execute(select(User)).scalar_one()
        assert user.email == "new@example.com"


def test_simultaneous_duplicate_signup_is_handled(auth_app, client, monkeypatch):
    original = User.set_password

    def create_competitor_first(user, password):
        competitor = User(email=user.email, role=User.ROLE_BORROWER)
        original(competitor, password)
        db.session.add(competitor)
        db.session.commit()
        original(user, password)

    monkeypatch.setattr(User, "set_password", create_competitor_first)

    response = post_form(client, "/register", registration_data())

    assert response.status_code == 200
    assert b"already exists" in response.data
    assert user_count(auth_app) == 1


def test_inactive_user_session_is_not_authenticated(auth_app, client):
    force_login(client, make_user(auth_app, active=False))

    response = client.get("/")

    assert b"Log out" not in response.data
