
import re

import pytest

from app import create_app
from app.extensions import db
from app.models import Lender, User


PASSWORD = "SyntheticTestPassword123"


class TestConfig:
    TESTING = True
    SECRET_KEY = "admin-review-route-test-secret"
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


@pytest.fixture
def admin_id(app):
    return create_user(
        app,
        User.ROLE_ADMIN,
        "admin@example.com",
    )


@pytest.fixture
def owner_id(app):
    return create_user(
        app,
        User.ROLE_OWNER,
        "owner@example.com",
    )


@pytest.fixture
def lender_id(app, owner_id):
    with app.app_context():
        lender = Lender(
            name="Synthetic Review Lending",
            description="Synthetic lender registration.",
            owner_user_id=owner_id,
            status=Lender.STATUS_PENDING,
        )

        db.session.add(lender)
        db.session.commit()

        return lender.id


def csrf_token(response):
    match = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"',
        response.get_data(as_text=True),
    )

    assert match is not None

    return match.group(1)


def force_login(client, user_id):
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True


def login(client, email):
    response = client.get("/login")

    return client.post(
        "/login",
        data={
            "email": email,
            "password": PASSWORD,
            "csrf_token": csrf_token(response),
        },
        follow_redirects=False,
    )


def review_url(lender_id):
    return f"/admin/lenders/{lender_id}"


def review_snapshot(app, lender_id):
    with app.app_context():
        lender = db.session.get(Lender, lender_id)

        return (
            lender.status,
            lender.reviewed_at,
            lender.reviewed_by_user_id,
            lender.rejection_reason,
        )


def assert_pending(app, lender_id):
    assert review_snapshot(app, lender_id) == (
        Lender.STATUS_PENDING,
        None,
        None,
        None,
    )


def test_admin_can_view_pending_registration(
    app,
    admin_id,
    lender_id,
):
    client = app.test_client()

    response = login(client, "admin@example.com")

    assert response.status_code == 302

    response = client.get(review_url(lender_id))

    assert response.status_code == 200
    assert b"Synthetic Review Lending" in response.data
    assert b"owner@example.com" in response.data
    assert b"Approve lender" in response.data
    assert b"Reject lender" in response.data

    csrf_token(response)

    assert_pending(app, lender_id)


def test_admin_can_approve_registration(
    app,
    admin_id,
    lender_id,
):
    client = app.test_client()

    login(client, "admin@example.com")

    url = review_url(lender_id)

    response = client.get(url)

    response = client.post(
        f"{url}/approve",
        data={
            "csrf_token": csrf_token(response),
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    assert (
        b"Lender registration approved successfully."
        in response.data
    )

    status, reviewed_at, reviewer, reason = (
        review_snapshot(app, lender_id)
    )

    assert status == Lender.STATUS_APPROVED
    assert reviewed_at is not None
    assert reviewer == admin_id
    assert reason is None

    assert b"Approve lender" not in response.data
    assert b"Reject lender" not in response.data
    assert b"admin@example.com" in response.data


def test_admin_can_reject_registration(
    app,
    admin_id,
    lender_id,
):
    client = app.test_client()

    login(client, "admin@example.com")

    url = review_url(lender_id)

    response = client.get(url)

    response = client.post(
        f"{url}/reject",
        data={
            "csrf_token": csrf_token(response),
            "reason": "  Insufficient business information.  ",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    assert (
        b"Lender registration rejected successfully."
        in response.data
    )

    status, reviewed_at, reviewer, reason = (
        review_snapshot(app, lender_id)
    )

    assert status == Lender.STATUS_REJECTED
    assert reviewed_at is not None
    assert reviewer == admin_id
    assert reason == "Insufficient business information."

    assert b"Insufficient business information." in response.data
    assert b"Approve lender" not in response.data
    assert b"Reject lender" not in response.data


@pytest.mark.parametrize(
    "reason",
    ["", "   ", "\n\t", "A" * 1001],
)
def test_invalid_rejection_reason(
    app,
    admin_id,
    lender_id,
    reason,
):
    client = app.test_client()

    force_login(client, admin_id)

    url = review_url(lender_id)

    response = client.get(url)

    response = client.post(
        f"{url}/reject",
        data={
            "csrf_token": csrf_token(response),
            "reason": reason,
        },
    )

    assert response.status_code == 400

    assert_pending(app, lender_id)


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("token", [None, "invalid-token"])
def test_csrf_protection(
    app,
    admin_id,
    lender_id,
    action,
    token,
):
    client = app.test_client()

    force_login(client, admin_id)

    url = review_url(lender_id)

    client.get(url)

    data = {"reason": "Synthetic rejection."}

    if token is not None:
        data["csrf_token"] = token

    response = client.post(
        f"{url}/{action}",
        data=data,
    )

    assert response.status_code == 400

    assert_pending(app, lender_id)


@pytest.mark.parametrize(
    "role,is_active",
    [
        (User.ROLE_OWNER, True),
        (User.ROLE_BORROWER, True),
        (User.ROLE_ADMIN, False),
    ],
)
@pytest.mark.parametrize(
    "action",
    ["view", "approve", "reject"],
)
def test_unauthorized_review_access(
    app,
    lender_id,
    role,
    is_active,
    action,
):
    actor_id = create_user(
        app,
        role,
        "unauthorized@example.com",
        is_active=is_active,
    )

    client = app.test_client()

    token = csrf_token(client.get("/login"))

    force_login(client, actor_id)

    url = review_url(lender_id)

    if action == "view":
        response = client.get(url)
    else:
        response = client.post(
            f"{url}/{action}",
            data={
                "csrf_token": token,
                "reason": "Unauthorized decision.",
            },
        )

    if is_active:
        assert response.status_code == 403
    else:
        assert response.status_code in (302, 403)

    assert_pending(app, lender_id)


@pytest.mark.parametrize(
    "action",
    ["view", "approve", "reject"],
)
def test_anonymous_review_access(
    app,
    lender_id,
    action,
):
    client = app.test_client()

    token = csrf_token(client.get("/login"))

    url = review_url(lender_id)

    if action == "view":
        response = client.get(url)
    else:
        response = client.post(
            f"{url}/{action}",
            data={
                "csrf_token": token,
                "reason": "Anonymous decision.",
            },
        )

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]

    assert_pending(app, lender_id)


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_review_actions_do_not_accept_get(
    app,
    admin_id,
    lender_id,
    action,
):
    client = app.test_client()

    force_login(client, admin_id)

    response = client.get(
        f"{review_url(lender_id)}/{action}"
    )

    assert response.status_code == 405

    assert_pending(app, lender_id)


@pytest.mark.parametrize(
    "action",
    ["view", "approve", "reject"],
)
def test_nonexistent_lender_returns_404(
    app,
    admin_id,
    action,
):
    client = app.test_client()

    token = csrf_token(client.get("/login"))

    force_login(client, admin_id)

    url = review_url(999999)

    if action == "view":
        response = client.get(url)
    else:
        response = client.post(
            f"{url}/{action}",
            data={
                "csrf_token": token,
                "reason": "Synthetic rejection.",
            },
        )

    assert response.status_code == 404


@pytest.mark.parametrize(
    "first_action",
    ["approve", "reject"],
)
@pytest.mark.parametrize(
    "second_action",
    ["approve", "reject"],
)
def test_finalized_registration_cannot_be_changed(
    app,
    admin_id,
    lender_id,
    first_action,
    second_action,
):
    client = app.test_client()

    force_login(client, admin_id)

    url = review_url(lender_id)

    token = csrf_token(client.get(url))

    response = client.post(
        f"{url}/{first_action}",
        data={
            "csrf_token": token,
            "reason": "Original rejection reason.",
        },
    )

    assert response.status_code == 302

    original_review = review_snapshot(app, lender_id)

    expected_status = (
        Lender.STATUS_APPROVED
        if first_action == "approve"
        else Lender.STATUS_REJECTED
    )

    assert original_review[0] == expected_status

    response = client.post(
        f"{url}/{second_action}",
        data={
            "csrf_token": token,
            "reason": "Replacement rejection reason.",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200

    assert (
        b"Only pending lender registrations can be reviewed."
        in response.data
    )

    assert review_snapshot(
        app,
        lender_id,
    ) == original_review


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_browser_cannot_override_review_metadata(
    app,
    admin_id,
    owner_id,
    lender_id,
    action,
):
    client = app.test_client()

    force_login(client, admin_id)

    url = review_url(lender_id)

    token = csrf_token(client.get(url))

    response = client.post(
        f"{url}/{action}",
        data={
            "csrf_token": token,
            "reason": "Synthetic rejection.",
            "actor_user_id": owner_id,
            "reviewed_by_user_id": owner_id,
            "owner_user_id": admin_id,
            "status": "pending",
            "reviewed_at": "2000-01-01",
            "rejection_reason": "Forged reason.",
        },
    )

    assert response.status_code == 302

    status, reviewed_at, reviewer, reason = (
        review_snapshot(app, lender_id)
    )

    expected_status = (
        Lender.STATUS_APPROVED
        if action == "approve"
        else Lender.STATUS_REJECTED
    )

    assert status == expected_status
    assert reviewer == admin_id
    assert reviewed_at is not None
    assert reviewed_at.year != 2000

    if action == "approve":
        assert reason is None
    else:
        assert reason == "Synthetic rejection."

    with app.app_context():
        lender = db.session.get(Lender, lender_id)

        assert lender.owner_user_id == owner_id


def test_dashboard_contains_review_navigation(
    app,
    admin_id,
    lender_id,
):
    client = app.test_client()

    force_login(client, admin_id)

    response = client.get("/admin/")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    pattern = (
        r'<a\s+href="'
        + re.escape(review_url(lender_id))
        + r'"[^>]*>\s*Review\s*</a>'
    )

    assert re.search(pattern, html)


def test_rejected_lender_has_read_only_details(
    app,
    admin_id,
    lender_id,
):
    client = app.test_client()

    force_login(client, admin_id)

    url = review_url(lender_id)

    token = csrf_token(client.get(url))

    response = client.post(
        f"{url}/reject",
        data={
            "csrf_token": token,
            "reason": "Synthetic rejection.",
        },
    )

    assert response.status_code == 302

    response = client.get("/admin/")

    html = response.get_data(as_text=True)

    pattern = (
        r'<a\s+href="'
        + re.escape(url)
        + r'"[^>]*>\s*View details\s*</a>'
    )

    assert re.search(pattern, html)

    response = client.get(url)

    assert response.status_code == 200
    assert b"Synthetic rejection." in response.data
    assert b"Approve lender" not in response.data
    assert b"Reject lender" not in response.data
