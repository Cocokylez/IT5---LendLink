from datetime import datetime, timezone

from app.extensions import db


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)

    loan_id = db.Column(
        db.Integer,
        db.ForeignKey("loans.id"),
        nullable=False,
        index=True,
    )

    amount = db.Column(db.Numeric(12, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    reference_number = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=True)

    # Payment form idempotency (one key per submitted payment form)
    submission_key = db.Column(db.String(64), nullable=True)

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

    loan = db.relationship("Loan", back_populates="payments")
    recorded_by = db.relationship("User")

    allocations = db.relationship(
    "PaymentAllocation",
    back_populates="payment",
    foreign_keys="PaymentAllocation.payment_id",
    passive_deletes="all",
    )

    reversal = db.relationship(
    "PaymentReversal",
    back_populates="payment",
    uselist=False,
    passive_deletes="all",
    )

    __table_args__ = (
        db.UniqueConstraint(
            "id",
            "loan_id",
            name="uq_payments_id_loan",
        ),
        db.UniqueConstraint(
            "submission_key",
            name="uq_payments_submission_key",
        ),
        db.CheckConstraint(
            "amount > 0",
            name="ck_payments_amount_positive",
        ),
    )

    def __repr__(self):
        return f"<Payment loan={self.loan_id} amount={self.amount}>"