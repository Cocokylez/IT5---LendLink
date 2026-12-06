
from datetime import datetime, timezone

from app.extensions import db


class Lender(db.Model):
    __tablename__ = "lenders"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)

    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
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

    owner = db.relationship(
        "User",
        back_populates="owned_lenders",
    )

    loan_offerings = db.relationship(
        "LoanOffering",
        back_populates="lender",
    )
