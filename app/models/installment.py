from datetime import datetime, timezone

from app.extensions import db


class Installment(db.Model):
    __tablename__ = "installments"

    id = db.Column(db.Integer, primary_key=True)

    loan_id = db.Column(
        db.Integer,
        db.ForeignKey("loans.id"),
        nullable=False,
        index=True,
    )

    installment_number = db.Column(db.Integer, nullable=False)
    due_date = db.Column(db.Date, nullable=False)

    amount_due = db.Column(db.Numeric(12, 2), nullable=False)
    amount_paid = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=0,
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="upcoming",
        index=True,
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    __table_args__ = (
        db.UniqueConstraint(
            "loan_id",
            "installment_number",
            name="uq_installment_loan_number",
        ),
        db.UniqueConstraint(
            "id",
            "loan_id",
            name="uq_installments_id_loan",
        ),
        db.CheckConstraint(
            "installment_number > 0",
            name="ck_installments_number_positive",
        ),
        db.CheckConstraint(
            "amount_due > 0",
            name="ck_installments_amount_due_positive",
        ),
        db.CheckConstraint(
            "amount_paid >= 0",
            name="ck_installments_amount_paid_nonnegative",
        ),
        db.CheckConstraint(
            "amount_paid <= amount_due",
            name="ck_installments_amount_paid_lte_due",
        ),
        db.CheckConstraint(
            "status IN ('upcoming', 'pending', 'overdue', 'paid')",
            name="ck_installments_valid_status",
        ),
    )

    loan = db.relationship("Loan", back_populates="installments")

    allocations = db.relationship(
        "PaymentAllocation",
        back_populates="installment",
        foreign_keys="PaymentAllocation.installment_id",
    )

    @property
    def outstanding_balance(self):
        return self.amount_due - self.amount_paid

    def __repr__(self):
        return (
            f"<Installment loan={self.loan_id} "
            f"number={self.installment_number} status={self.status}>"
        )
