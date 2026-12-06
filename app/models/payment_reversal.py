
from datetime import datetime, timezone

from app.extensions import db


class PaymentReversal(db.Model):
    __tablename__ = "payment_reversals"

    id = db.Column(db.Integer, primary_key=True)

    payment_id = db.Column(
        db.Integer,
        db.ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )

    reason = db.Column(db.Text, nullable=False)

    reversed_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
    )

    reversed_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    payment = db.relationship(
        "Payment",
        back_populates="reversal",
    )

    reversed_by = db.relationship("User")

    def __repr__(self):
        return (
            f"<PaymentReversal payment={self.payment_id} "
            f"reversed_by={self.reversed_by_user_id}>"
        )
