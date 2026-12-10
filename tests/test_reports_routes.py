from datetime import date

from flask_wtf.csrf import generate_csrf
import app.reports.routes

from app.models import User, Lender
from app.reports import reports


def register_reports_blueprint(app):
    if "reports" not in app.blueprints:
        app.register_blueprint(reports)

    app.jinja_env.globals["csrf_token"] = generate_csrf


def create_owner(session, email):
    owner = User(
        email=email,
        role=User.ROLE_OWNER,
    )
    owner.set_password("test-password")
    session.add(owner)
    session.commit()
    return owner


def login_as(client, user):
    with client.session_transaction() as flask_session:
        flask_session["_user_id"] = str(user.id)
        flask_session["_fresh"] = True


def test_reports_dashboard_requires_login(app):
    register_reports_blueprint(app)

    client = app.test_client()
    response = client.get("/reports/")

    assert response.status_code == 302
    assert "/login" in response.location


def test_reports_dashboard_blocks_borrower(app, session):
    register_reports_blueprint(app)

    borrower = User(
        email="borrower-route@example.com",
        role=User.ROLE_BORROWER,
    )
    borrower.set_password("test-password")
    session.add(borrower)
    session.commit()

    client = app.test_client()
    login_as(client, borrower)

    response = client.get("/reports/")

    assert response.status_code == 403


def test_reports_dashboard_requires_an_approved_lender(app, session):
    register_reports_blueprint(app)

    owner = create_owner(session, "owner-empty@example.com")

    client = app.test_client()
    login_as(client, owner)

    response = client.get("/reports/")

    assert response.status_code == 403


def test_reports_dashboard_shows_only_owners_lender(app, session):
    register_reports_blueprint(app)

    owner = create_owner(session, "owner-route@example.com")
    other_owner = create_owner(session, "other-owner-route@example.com")

    own_lender = Lender(
        name="My Test Lender",
        status="approved",
        owner_user_id=owner.id,
    )

    other_lender = Lender(
        name="Other Test Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )

    session.add_all([own_lender, other_lender])
    session.commit()

    client = app.test_client()
    login_as(client, owner)

    response = client.get("/reports/")

    assert response.status_code == 200
    assert b"My Test Lender" in response.data
    assert b"Other Test Lender" not in response.data


def test_reports_dashboard_rejects_another_owners_lender(app, session):
    register_reports_blueprint(app)

    owner = create_owner(session, "owner-isolation@example.com")
    other_owner = create_owner(session, "other-owner-isolation@example.com")

    own_lender = Lender(
        name="Own Lender",
        status="approved",
        owner_user_id=owner.id,
    )

    other_lender = Lender(
        name="Other Owner Lender",
        status="approved",
        owner_user_id=other_owner.id,
    )

    session.add_all([own_lender, other_lender])
    session.commit()

    client = app.test_client()
    login_as(client, owner)

    response = client.get(
        f"/reports/?lender_id={other_lender.id}"
    )

    assert response.status_code == 404


def test_reports_dashboard_rejects_invalid_date_range(app, session):
    register_reports_blueprint(app)

    owner = create_owner(session, "owner-dates@example.com")

    lender = Lender(
        name="Date Test Lender",
        status="approved",
        owner_user_id=owner.id,
    )

    session.add(lender)
    session.commit()

    client = app.test_client()
    login_as(client, owner)

    response = client.get(
        f"/reports/?lender_id={lender.id}"
        "&start_date=2026-02-01"
        "&end_date=2026-01-01"
    )

    assert response.status_code == 400


def test_reports_dashboard_passes_collection_date_filters(
    app, session, monkeypatch
):
    register_reports_blueprint(app)

    owner = create_owner(session, "owner-filter@example.com")

    lender = Lender(
        name="Filter Test Lender",
        status="approved",
        owner_user_id=owner.id,
    )
    session.add(lender)
    session.commit()

    captured = {}

    def fake_get_lender_report(
        lender_id,
        start_date=None,
        end_date=None,
        as_of=None,
        *,
        actor_user_id,
    ):
        captured["actor_user_id"] = actor_user_id
        captured["lender_id"] = lender_id
        captured["start_date"] = start_date
        captured["end_date"] = end_date
        captured["as_of"] = as_of

        return {
            "total_loans": 0,
            "active_loans": 0,
            "completed_loans": 0,
            "pending_applications": 0,
            "outstanding_balance": 0,
            "total_collections": 0,
            "total_principal_disbursed": 0,
            "total_repayment_receivable": 0,
            "overdue_installment_count": 0,
            "total_overdue_balance": 0,
        }

    monkeypatch.setattr(
        "app.reports.routes.get_lender_report",
        fake_get_lender_report,
    )

    monkeypatch.setattr(
        "app.reports.routes.ph_today",
        lambda: date(2026, 12, 9),
    )

    client = app.test_client()
    login_as(client, owner)

    response = client.get(
        f"/reports/?lender_id={lender.id}"
        "&start_date=2026-02-01"
        "&end_date=2026-02-28"
    )

    assert response.status_code == 200
    assert captured["actor_user_id"] == owner.id
    assert captured["lender_id"] == lender.id
    assert captured["start_date"] == date(2026, 2, 1)
    assert captured["end_date"] == date(2026, 2, 28)
    assert captured["as_of"] == date(2026, 12, 9)
