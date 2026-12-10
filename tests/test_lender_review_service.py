
from datetime import datetime, timezone

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app import create_app
from app.extensions import db
from app.models import Lender, User
from app.services.lender_review_service import (
    approve_lender,
    reject_lender,
    MAX_REJECTION_REASON_LENGTH,
)


class TestConfig:
    TESTING = True
    SECRET_KEY = "lender-review-test-secret"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False


@pytest.fixture
def app():
    application = create_app(TestConfig)

    with application.app_context():
        db.create_all()

        yield application

        db.session.remove()
        db.drop_all()


def create_user(role, email, is_active=True):
    user = User(
        email=email,
        role=role,
        is_active=is_active,
    )

    user.set_password("SyntheticTestPassword123")

    db.session.add(user)
    db.session.commit()

    return user


@pytest.fixture
def admin_user(app):
    return create_user(
        User.ROLE_ADMIN,
        "admin@example.com",
    )


@pytest.fixture
def owner_user(app):
    return create_user(
        User.ROLE_OWNER,
        "owner@example.com",
    )


@pytest.fixture
def pending_lender(app, owner_user):
    lender = Lender(
        name="Synthetic Test Lending",
        description="Test lender registration.",
        owner_user_id=owner_user.id,
        status=Lender.STATUS_PENDING,
    )

    db.session.add(lender)
    db.session.commit()

    return lender


def assert_unreviewed(lender_id):
    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert lender.status == Lender.STATUS_PENDING
    assert lender.reviewed_at is None
    assert lender.reviewed_by_user_id is None
    assert lender.rejection_reason is None


def test_approve_pending_lender(admin_user, pending_lender):
    lender_id = pending_lender.id
    admin_id = admin_user.id

    before = datetime.now(timezone.utc)

    approve_lender(lender_id, admin_id)

    after = datetime.now(timezone.utc)

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert lender.status == Lender.STATUS_APPROVED
    assert lender.reviewed_by_user_id == admin_id
    assert lender.reviewed_at is not None
    assert lender.rejection_reason is None

    reviewed_at = lender.reviewed_at

    if reviewed_at.tzinfo is None:
        reviewed_at = reviewed_at.replace(tzinfo=timezone.utc)

    assert before <= reviewed_at <= after


def test_reject_pending_lender(admin_user, pending_lender):
    lender_id = pending_lender.id
    admin_id = admin_user.id

    reject_lender(
        lender_id,
        admin_id,
        "  Insufficient business information.  ",
    )

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert lender.status == Lender.STATUS_REJECTED
    assert lender.reviewed_by_user_id == admin_id
    assert lender.reviewed_at is not None
    assert lender.rejection_reason == (
        "Insufficient business information."
    )


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.parametrize(
    "role,is_active",
    [
        (User.ROLE_BORROWER, True),
        (User.ROLE_OWNER, True),
        (User.ROLE_ADMIN, False),
    ],
)
def test_unauthorized_actor_cannot_review(
    app,
    pending_lender,
    decision,
    role,
    is_active,
):
    actor = create_user(
        role,
        "unauthorized@example.com",
        is_active=is_active,
    )

    lender_id = pending_lender.id

    with pytest.raises(
        PermissionError,
        match="Only active administrators",
    ):
        if decision == "approve":
            approve_lender(lender_id, actor.id)
        else:
            reject_lender(
                lender_id,
                actor.id,
                "Test rejection.",
            )

    assert_unreviewed(lender_id)


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_nonexistent_actor_cannot_review(
    pending_lender,
    decision,
):
    lender_id = pending_lender.id

    with pytest.raises(PermissionError):
        if decision == "approve":
            approve_lender(lender_id, 999999)
        else:
            reject_lender(
                lender_id,
                999999,
                "Test rejection.",
            )

    assert_unreviewed(lender_id)


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_nonexistent_lender(admin_user, decision):
    with pytest.raises(ValueError, match="Lender not found"):
        if decision == "approve":
            approve_lender(999999, admin_user.id)
        else:
            reject_lender(
                999999,
                admin_user.id,
                "Test rejection.",
            )


@pytest.mark.parametrize(
    "initial_status",
    [
        Lender.STATUS_APPROVED,
        Lender.STATUS_REJECTED,
    ],
)
@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_reviewed_lender_cannot_be_reviewed_again(
    admin_user,
    pending_lender,
    initial_status,
    decision,
):
    lender_id = pending_lender.id
    admin_id = admin_user.id

    if initial_status == Lender.STATUS_APPROVED:
        approve_lender(lender_id, admin_id)
    else:
        reject_lender(
            lender_id,
            admin_id,
            "Original rejection reason.",
        )

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    original_review = (
        lender.status,
        lender.reviewed_at,
        lender.reviewed_by_user_id,
        lender.rejection_reason,
    )

    with pytest.raises(
        ValueError,
        match="Only pending lender registrations",
    ):
        if decision == "approve":
            approve_lender(lender_id, admin_id)
        else:
            reject_lender(
                lender_id,
                admin_id,
                "Replacement rejection reason.",
            )

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert (
        lender.status,
        lender.reviewed_at,
        lender.reviewed_by_user_id,
        lender.rejection_reason,
    ) == original_review


@pytest.mark.parametrize(
    "reason",
    [
        None,
        "",
        "   ",
        "\n\t",
        123,
        [],
    ],
)
def test_invalid_rejection_reason(
    admin_user,
    pending_lender,
    reason,
):
    lender_id = pending_lender.id

    with pytest.raises(
        ValueError,
        match="A rejection reason is required",
    ):
        reject_lender(
            lender_id,
            admin_user.id,
            reason,
        )

    assert_unreviewed(lender_id)


def test_rejection_reason_maximum_length(
    admin_user,
    pending_lender,
):
    reason = "A" * MAX_REJECTION_REASON_LENGTH

    lender = reject_lender(
        pending_lender.id,
        admin_user.id,
        reason,
    )

    assert lender.status == Lender.STATUS_REJECTED
    assert lender.rejection_reason == reason


def test_rejection_reason_exceeds_maximum_length(
    admin_user,
    pending_lender,
):
    lender_id = pending_lender.id

    reason = "A" * (MAX_REJECTION_REASON_LENGTH + 1)

    with pytest.raises(
        ValueError,
        match="cannot exceed 1,000 characters",
    ):
        reject_lender(
            lender_id,
            admin_user.id,
            reason,
        )

    assert_unreviewed(lender_id)


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_review_preserves_lender_and_owner_information(
    admin_user,
    owner_user,
    pending_lender,
    decision,
):
    lender_id = pending_lender.id

    original_information = (
        pending_lender.name,
        pending_lender.description,
        pending_lender.owner_user_id,
        pending_lender.created_at,
        owner_user.email,
        owner_user.role,
        owner_user.password_hash,
        owner_user.is_active,
    )

    if decision == "approve":
        approve_lender(lender_id, admin_user.id)
    else:
        reject_lender(
            lender_id,
            admin_user.id,
            "Test rejection.",
        )

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert (
        lender.name,
        lender.description,
        lender.owner_user_id,
        lender.created_at,
        lender.owner.email,
        lender.owner.role,
        lender.owner.password_hash,
        lender.owner.is_active,
    ) == original_information


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_review_rolls_back_on_database_failure(
    admin_user,
    pending_lender,
    monkeypatch,
    decision,
):
    lender_id = pending_lender.id
    admin_id = admin_user.id

    def failing_commit():
        db.session.flush()
        raise SQLAlchemyError("Simulated database failure.")

    with monkeypatch.context() as patch:
        patch.setattr(
            db.session,
            "commit",
            failing_commit,
        )

        with pytest.raises(
            SQLAlchemyError,
            match="Simulated database failure",
        ):
            if decision == "approve":
                approve_lender(lender_id, admin_id)
            else:
                reject_lender(
                    lender_id,
                    admin_id,
                    "Test rejection.",
                )

    assert_unreviewed(lender_id)


def test_legacy_approved_lender_is_preserved(
    admin_user,
    pending_lender,
):
    pending_lender.status = Lender.STATUS_APPROVED
    db.session.commit()

    lender_id = pending_lender.id

    with pytest.raises(
        ValueError,
        match="Only pending lender registrations",
    ):
        approve_lender(lender_id, admin_user.id)

    db.session.expire_all()

    lender = db.session.get(Lender, lender_id)

    assert lender.status == Lender.STATUS_APPROVED
    assert lender.reviewed_at is None
    assert lender.reviewed_by_user_id is None
    assert lender.rejection_reason is None
