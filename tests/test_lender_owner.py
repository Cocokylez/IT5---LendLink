import re

import pytest
from flask_wtf import CSRFProtect

from app import create_app
from app.extensions import db
from app.lender import lender
from app.lender import routes  # noqa: F401
from app.models import Lender, User
from conftest import TestConfig


@pytest.fixture
def app():
    app = create_app(TestConfig)

    if "csrf" not in app.extensions:
        CSRFProtect(app)

    if lender.name not in app.blueprints:
        app.register_blueprint(lender)

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def records(session):
    owner = User(
        email="owner@example.com",
        password_hash="unused",
        role=User.ROLE_OWNER,
    )
    other = User(
        email="other@example.com",
        password_hash="unused",
        role=User.ROLE_OWNER,
    )
    borrower = User(
        email="borrower@example.com",
        password_hash="unused",
        role=User.ROLE_BORROWER,
    )

    mine = Lender(
        name="My lender",
        description="Original",
        status="approved",
        owner=owner,
    )
    theirs = Lender(
        name="Other lender",
        status="approved",
        owner=other,
    )

    session.add_all([mine, theirs, borrower])
    session.commit()

    return {
        "owner": owner.id,
        "borrower": borrower.id,
        "mine": mine.id,
        "theirs": theirs.id,
    }


def signed_in(app, user_id):
    client = app.test_client()

    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True

    return client


def profile_path(lender_id):
    return f"/owner/lenders/{lender_id}/profile"


def form_token(client, path):
    response = client.get(path)
    assert response.status_code == 200

    token = re.search(
        r'name="csrf_token"[^>]*value="([^"]+)"',
        response.text,
    )
    assert token is not None
    return token.group(1)


def test_owner_sees_only_their_lender(app, records):
    client = signed_in(app, records["owner"])
    response = client.get("/owner/")

    assert response.status_code == 200
    assert "My lender" in response.text
    assert "Other lender" not in response.text
    assert profile_path(records["mine"]) in response.text


def test_owner_cannot_access_or_change_other_profile(app, session, records):
    client = signed_in(app, records["owner"])
    token = form_token(client, profile_path(records["mine"]))
    path = profile_path(records["theirs"])

    assert client.get(path).status_code == 404

    response = client.post(
        path,
        data={"name": "Changed", "csrf_token": token},
    )
    assert response.status_code == 404

    session.expire_all()
    assert session.get(Lender, records["theirs"]).name == "Other lender"


def test_anonymous_cannot_access_owner_dashboard(app):
    assert app.test_client().get("/owner/").status_code == 302


def test_borrower_cannot_access_owner_dashboard(app, records):
    client = signed_in(app, records["borrower"])

    assert client.get("/owner/").status_code == 403
    assert client.get(profile_path(records["mine"])).status_code == 403


def test_validation_and_csrf_leave_profile_unchanged(app, session, records):
    client = signed_in(app, records["owner"])
    path = profile_path(records["mine"])
    token = form_token(client, path)

    assert client.post(path, data={"name": "Changed"}).status_code == 400

    response = client.post(
        path,
        data={"name": "  ", "csrf_token": token},
    )
    assert response.status_code == 400

    session.expire_all()
    assert session.get(Lender, records["mine"]).name == "My lender"


def test_owner_updates_profile_without_changing_owner_or_status(
    app, session, records
):
    client = signed_in(app, records["owner"])
    path = profile_path(records["mine"])
    token = form_token(client, path)

    response = client.post(
        path,
        data={
            "name": "  Updated lender  ",
            "description": "  New description  ",
            "owner_user_id": "999",
            "status": "rejected",
            "csrf_token": token,
        },
    )

    assert response.status_code == 302

    session.expire_all()
    updated = session.get(Lender, records["mine"])
    assert updated.name == "Updated lender"
    assert updated.description == "New description"
    assert updated.owner_user_id == records["owner"]
    assert updated.status == "approved"