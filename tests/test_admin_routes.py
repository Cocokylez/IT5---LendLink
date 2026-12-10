
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import Lender, User


PASSWORD = "SyntheticTestPassword123"


class TestConfig:
    TESTING = True
    SECRET_KEY = "admin-route-test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True


@pytest.fixture
def app():
    application = create_app(TestConfig)

    with application.app_context():
        db.create_all()

    yield application

    with application.app_context():
        db.session.remove()
        db.drop_all()


def create_user(app, role, email, is_active=True):
    with app.app_context():
        user = User(
            email=email,
            role=role,
            is_active=is_active,
        )
        user.set_password(PASSWORD)

        db.session.add(user)
        db.session.commit()

        return user.id


def create_lender(app, owner_id, name, status):
    with app.app_context():
        lender = Lender(
            name=name,
            owner_user_id=owner_id,
            status=status,
        )

        db.session.add(lender)
        db.session.commit()

        return lender.id


def login(client, email, password=PASSWORD):
    response = client.get("/login")

    match = re.search(
        rb'name="csrf_token"[^>]*value="([^"]+)"',
        response.data,
    )

    assert match is not None

    return client.post(
        "/login",
        data={
            "email": email,
            "password": password,
            "csrf_token": match.group(1).decode(),
        },
        follow_redirects=False,
    )


def force_login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def test_anonymous_admin_access_redirects_to_login(app):
    client = app.test_client()

    response = client.get("/admin/")

    assert response.status_code == 302
    assert response.headers["Location"].startswith("/login")


def test_admin_login_redirects_to_admin_dashboard(app):
    create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    client = app.test_client()
    response = login(client, "admin@example.com")

    assert response.status_code == 302
    assert response.headers["Location"] == "/admin/"

    dashboard = client.get("/admin/")

    assert dashboard.status_code == 200
    assert b"Administrator dashboard" in dashboard.data


@pytest.mark.parametrize(
    "role",
    [User.ROLE_BORROWER, User.ROLE_OWNER],
)
def test_non_admin_cannot_access_admin_dashboard(app, role):
    user_id = create_user(
        app,
        role,
        f"{role}@example.com",
    )

    client = app.test_client()
    force_login(client, user_id)

    response = client.get("/admin/")

    assert response.status_code == 403


def test_inactive_admin_cannot_login(app):
    create_user(
        app,
        User.ROLE_ADMIN,
        "inactive@example.com",
        is_active=False,
    )

    client = app.test_client()
    response = login(client, "inactive@example.com")

    assert response.status_code == 200
    assert b"This account is inactive" in response.data

    with client.session_transaction() as session:
        assert "_user_id" not in session


def test_inactive_admin_session_cannot_access_dashboard(app):
    user_id = create_user(
        app,
        User.ROLE_ADMIN,
        "inactive@example.com",
        is_active=False,
    )

    client = app.test_client()
    force_login(client, user_id)

    response = client.get("/admin/")

    assert response.status_code in (302, 403)


def test_admin_invalid_password_is_rejected(app):
    create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    client = app.test_client()

    response = login(
        client,
        "admin@example.com",
        password="IncorrectPassword123",
    )

    assert response.status_code == 200
    assert b"Invalid email or password" in response.data

    with client.session_transaction() as session:
        assert "_user_id" not in session


def test_admin_dashboard_empty_state(app):
    user_id = create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    client = app.test_client()
    force_login(client, user_id)

    response = client.get("/admin/")

    assert response.status_code == 200
    assert b"No lender registrations found." in response.data


def test_admin_dashboard_displays_all_lender_statuses(app):
    admin_id = create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    owner_id = create_user(
        app,
        User.ROLE_OWNER,
        "owner@example.com",
    )

    create_lender(
        app,
        owner_id,
        "Approved Test Lending",
        Lender.STATUS_APPROVED,
    )

    create_lender(
        app,
        owner_id,
        "Rejected Test Lending",
        Lender.STATUS_REJECTED,
    )

    create_lender(
        app,
        owner_id,
        "Pending Test Lending",
        Lender.STATUS_PENDING,
    )

    client = app.test_client()
    force_login(client, admin_id)

    response = client.get("/admin/")

    assert response.status_code == 200

    assert b"Approved Test Lending" in response.data
    assert b"Rejected Test Lending" in response.data
    assert b"Pending Test Lending" in response.data
    assert b"owner@example.com" in response.data

    pending_position = response.data.index(
        b"Pending Test Lending"
    )

    approved_position = response.data.index(
        b"Approved Test Lending"
    )

    rejected_position = response.data.index(
        b"Rejected Test Lending"
    )

    assert pending_position < approved_position
    assert approved_position < rejected_position


def test_admin_dashboard_summary_counts(app):
    admin_id = create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    owner_id = create_user(
        app,
        User.ROLE_OWNER,
        "owner@example.com",
    )

    statuses = [
        Lender.STATUS_PENDING,
        Lender.STATUS_PENDING,
        Lender.STATUS_APPROVED,
        Lender.STATUS_REJECTED,
    ]

    for index, status in enumerate(statuses):
        create_lender(
            app,
            owner_id,
            f"Test Lending {index}",
            status,
        )

    client = app.test_client()
    force_login(client, admin_id)

    response = client.get("/admin/")

    assert response.status_code == 200

    expected_counts = {
        "Total lenders": 4,
        "Pending review": 2,
        "Approved": 1,
        "Rejected": 1,
    }

    for label, count in expected_counts.items():
        pattern = (
            re.escape(label.encode())
            + rb"</h2>\s*<p[^>]*>\s*"
            + str(count).encode()
            + rb"\s*</p>"
        )

        assert re.search(pattern, response.data), label


@pytest.mark.parametrize(
    "path",
    [
        "/owner/",
        "/borrower/",
        "/payments/",
        "/reports/",
        "/owner/lenders/1/profile",
        "/owner/lenders/1/offerings",
        "/owner/lenders/1/applications",
        "/payments/loan/1",
        "/payments/loan/1/history",
    ],
)
def test_admin_cannot_access_operational_dashboards(app, path):
    admin_id = create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    client = app.test_client()
    force_login(client, admin_id)

    response = client.get(path)

    assert response.status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/login",
        "/register",
        "/register/lender",
    ],
)
def test_authenticated_admin_redirects_to_dashboard(app, path):
    admin_id = create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )

    client = app.test_client()
    force_login(client, admin_id)

    response = client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"] == "/admin/"
