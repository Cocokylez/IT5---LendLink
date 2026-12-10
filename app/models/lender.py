from datetime import datetime, timezone

from app.extensions import db


class Lender(db.Model):
    __tablename__ = "lenders"

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"

    VALID_STATUSES = {
        STATUS_PENDING,
        STATUS_APPROVED,
        STATUS_REJECTED,
    }

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)

    status = db.Column(
        db.String(20),
        nullable=False,
        default=STATUS_PENDING,
    )

    owner_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    reviewed_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True,
    )

    reviewed_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            name="fk_lenders_reviewed_by_user",
        ),
        nullable=True,
    )

    rejection_reason = db.Column(
        db.Text,
        nullable=True,
    )

    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_lenders_valid_status",
        ),
    )

    owner = db.relationship(
        "User",
        back_populates="owned_lenders",
        foreign_keys=[owner_user_id],
    )

    reviewed_by = db.relationship(
        "User",
        foreign_keys=[reviewed_by_user_id],
    )

    loan_offerings = db.relationship(
        "LoanOffering",
        back_populates="lender",
    )