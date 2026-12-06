from sqlalchemy import and_
from sqlalchemy.orm import foreign

from app.extensions import db
from app.models.installment import Installment
from app.models.payment import Payment


class PaymentAllocation(db.Model):
    __tablename__ = "payment_allocations"

    id = db.Column(db.Integer, primary_key=True)

    payment_id = db.Column(db.Integer, nullable=False, index=True)
    installment_id = db.Column(db.Integer, nullable=False, index=True)
    loan_id = db.Column(db.Integer, nullable=False, index=True)

    amount = db.Column(db.Numeric(12, 2), nullable=False)

    payment = db.relationship(
        "Payment",
        back_populates="allocations",
        primaryjoin=lambda: and_(
            Payment.id == foreign(PaymentAllocation.payment_id),
            Payment.loan_id == PaymentAllocation.loan_id,
        ),
        foreign_keys=lambda: [PaymentAllocation.payment_id],
    )

    installment = db.relationship(
        "Installment",
        back_populates="allocations",
        primaryjoin=lambda: and_(
            Installment.id == foreign(PaymentAllocation.installment_id),
            Installment.loan_id == PaymentAllocation.loan_id,
        ),
        foreign_keys=lambda: [PaymentAllocation.installment_id],
    )

    __table_args__ = (
        db.ForeignKeyConstraint(
            ["payment_id", "loan_id"],
            ["payments.id", "payments.loan_id"],
            name="fk_payment_allocations_payment_loan",
        ),
        db.ForeignKeyConstraint(
            ["installment_id", "loan_id"],
            ["installments.id", "installments.loan_id"],
            name="fk_payment_allocations_installment_loan",
        ),
        db.CheckConstraint(
            "amount > 0",
            name="ck_payment_allocations_amount_positive",
        ),
    )

    def __repr__(self):
        return (
            f"<PaymentAllocation payment={self.payment_id} "
            f"installment={self.installment_id} "
            f"loan={self.loan_id} amount={self.amount}>"
        )
