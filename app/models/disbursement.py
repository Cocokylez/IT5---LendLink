
from datetime import datetime, timezone

from app.extensions import db


class Disbursement(db.Model):
    __tablename__ = "disbursements"

    id = db.Column(db.Integer, primary_key=True)

    loan_id = db.Column(
        db.Integer,
        db.ForeignKey("loans.id"),
        nullable=False,
        unique=True,
    )

    amount = db.Column(db.Numeric(12, 2), nullable=False)
    disbursed_at = db.Column(db.DateTime(timezone=True), nullable=False)
    reference_number = db.Column(db.String(100), nullable=True)
    recorded_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=False,
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.CheckConstraint(
            "amount > 0",
            name="ck_disbursements_amount_positive",
        ),
    )

    loan = db.relationship("Loan", back_populates="disbursement")
    recorded_by = db.relationship("User")

    def __repr__(self):
        return f"<Disbursement loan={self.loan_id} amount={self.amount}>"
