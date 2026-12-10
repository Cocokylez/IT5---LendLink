"""Tests for role-based login redirection and authenticated navigation."""

import re

import pytest

from app import create_app
from app.extensions import db
from app.models import BorrowerProfile, Lender, User


class NavTestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def nav_app():
    app = create_app(NavTestConfig)
    with app.app_context():
        db.create_all()
    yield app
    with app.app_context():
        db.drop_all()


@pytest.fixture
def nav_client(nav_app):
    return nav_app.test_client()


def make_borrower(app, email="borrower@example.com", with_profile=True):
    with app.app_context():
        user = User(email=email, role=User.ROLE_BORROWER)
        user.set_password("test-password")
        db.session.add(user)

        if with_profile:
            db.session.add(
                BorrowerProfile(
                    first_name="Test",
                    last_name="Borrower",
                    user=user,
                )
            )

        db.session.commit()
        return user.get_id()


def make_owner(app, email="owner@example.com"):
    with app.app_context():
        user = User(email=email, role=User.ROLE_OWNER)
        user.set_password("test-password")
        db.session.add(Lender(
            name="Approved lender", owner=user, status=Lender.STATUS_APPROVED
        ))
        db.session.commit()
        return user.get_id()


def force_login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = user_id


def csrf_token(client, path="/login"):
    page = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token"[^>]*value="([^"]+)"', page).group(1)


def login(client, email, password="test-password", next_url=None):
    token = csrf_token(client)
    data = {"email": email, "password": password, "csrf_token": token}

    if next_url is None:
        return client.post("/login", data=data)

    return client.post("/login", query_string={"next": next_url}, data=data)


# ---------------------------------------------------------------- redirection


def test_borrower_login_redirects_to_borrower_dashboard(nav_app, nav_client):
    make_borrower(nav_app)

    response = login(nav_client, "borrower@example.com")

    assert response.status_code == 302
    assert response.headers["Location"] == "/borrower/"


def test_owner_login_redirects_to_owner_dashboard(nav_app, nav_client):
    make_owner(nav_app)

    response = login(nav_client, "owner@example.com")

    assert response.status_code == 302
    assert response.headers["Location"] == "/owner/"


def test_invalid_credentials_do_not_redirect(nav_app, nav_client):
    make_borrower(nav_app)

    response = login(nav_client, "borrower@example.com", password="wrong-password")

    assert response.status_code == 200
    assert b"Invalid email or password." in response.data


# ------------------------------------------------- authenticated auth pages


@pytest.mark.parametrize(
    "role, expected_location",
    [("borrower", "/borrower/"), ("owner", "/owner/")],
)
@pytest.mark.parametrize("path", ["/login", "/register"])
def test_authenticated_user_is_redirected_from_auth_pages(
    nav_app, nav_client, role, expected_location, path
):
    factory = make_borrower if role == "borrower" else make_owner
    force_login(nav_client, factory(nav_app))

    response = nav_client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"] == expected_location


# ------------------------------------------------------- unsafe next handling


@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.example.com",
        "//evil.example.com",
        "/\\evil.example.com",
        "/owner/applications/1",
    ],
)
def test_login_ignores_next_parameter(nav_app, nav_client, next_url):
    make_borrower(nav_app)

    response = login(nav_client, "borrower@example.com", next_url=next_url)

    assert response.status_code == 302
    assert response.headers["Location"] == "/borrower/"


# ----------------------------------------------------------------- navigation


def test_borrower_navigation_shows_borrower_links(nav_app, nav_client):
    force_login(nav_client, make_borrower(nav_app))

    body = nav_client.get("/").get_data(as_text=True)

    assert 'href="/borrower/"' in body
    assert 'href="/borrower/lenders"' in body
    assert 'href="/borrower/offerings"' in body
    assert 'href="/borrower/applications"' in body
    assert 'href="/owner/"' not in body
    assert 'href="/reports/"' not in body
    assert 'href="/payments/"' not in body


def test_owner_navigation_shows_owner_links(nav_app, nav_client):
    force_login(nav_client, make_owner(nav_app))

    body = nav_client.get("/").get_data(as_text=True)

    assert 'href="/owner/"' in body
    assert 'href="/reports/"' in body
    assert 'href="/payments/"' in body
    assert 'href="/borrower/"' not in body


def test_guest_navigation_shows_guest_links(nav_client):
    body = nav_client.get("/").get_data(as_text=True)

    assert 'href="/login"' in body
    assert 'href="/register"' in body
    assert 'href="/borrower/"' not in body
    assert 'href="/owner/"' not in body
    assert "Log out" not in body


# ------------------------------------------------- cross-role access control


def test_borrower_cannot_access_owner_dashboard(nav_app, nav_client):
    force_login(nav_client, make_borrower(nav_app))

    assert nav_client.get("/owner/").status_code == 403


def test_owner_cannot_access_borrower_dashboard(nav_app, nav_client):
    force_login(nav_client, make_owner(nav_app))

    assert nav_client.get("/borrower/").status_code == 403


# ------------------------------------------------------- logout preservation


def test_logout_still_requires_post(nav_app, nav_client):
    make_borrower(nav_app)

    assert nav_client.get("/logout").status_code == 405


def test_logout_requires_csrf_token(nav_app, nav_client):
    force_login(nav_client, make_borrower(nav_app))

    assert nav_client.post("/logout").status_code == 400


# ------------------------------------------- redirect target actually renders


def test_borrower_redirect_target_renders(nav_app, nav_client):
    make_borrower(nav_app)
    response = login(nav_client, "borrower@example.com")

    assert nav_client.get(response.headers["Location"]).status_code == 200


def test_owner_redirect_target_renders(nav_app, nav_client):
    make_owner(nav_app)
    response = login(nav_client, "owner@example.com")

    assert nav_client.get(response.headers["Location"]).status_code == 200
