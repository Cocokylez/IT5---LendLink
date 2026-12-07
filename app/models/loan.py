from datetime import datetime, timezone

from app.extensions import db


class Loan(db.Model):
    __tablename__ = "loans"

    id = db.Column(db.Integer, primary_key=True)

    # Loan parties
    borrower_profile_id = db.Column(
        db.Integer,
        db.ForeignKey("borrower_profiles.id"),
        nullable=False,
        index=True,
    )

    lender_id = db.Column(
        db.Integer,
        db.ForeignKey("lenders.id"),
        nullable=False,
        index=True,
    )

    # Loan offering
    loan_offering_id = db.Column(
        db.Integer,
        nullable=True,
        index=True,
    )

    # Application idempotency
    application_submission_key = db.Column(
        db.String(64),
        nullable=True,
    )

    # Agreed loan terms
    principal = db.Column(db.Numeric(12, 2), nullable=False)
    monthly_interest_rate = db.Column(db.Numeric(7, 4), nullable=False)
    term_months = db.Column(db.Integer, nullable=False)

    # Loan lifecycle
    status = db.Column(
        db.String(20),
        nullable=False,
        default="pending",
        index=True,
    )

    rejection_reason = db.Column(db.Text, nullable=True)

    # Important dates
    approved_at = db.Column(db.DateTime(timezone=True), nullable=True)
    disbursed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        db.UniqueConstraint(
            "application_submission_key",
            name="uq_loans_application_submission_key",
        ),
        db.ForeignKeyConstraint(
            ["loan_offering_id", "lender_id"],
            ["loan_offerings.id", "loan_offerings.lender_id"],
            name="fk_loans_offering_lender",
        ),
        db.CheckConstraint(
            "principal > 0",
            name="ck_loans_principal_positive",
        ),
        db.CheckConstraint(
            "monthly_interest_rate >= 0",
            name="ck_loans_interest_nonnegative",
        ),
        db.CheckConstraint(
            "term_months > 0",
            name="ck_loans_term_positive",
        ),
        db.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'active', 'completed')",
            name="ck_loans_valid_status",
        ),
    )

    # Relationships
    borrower = db.relationship("BorrowerProfile")
    lender = db.relationship("Lender")

    loan_offering = db.relationship(
        "LoanOffering",
        foreign_keys=[loan_offering_id],
        primaryjoin=(
            "and_("
            "Loan.loan_offering_id == LoanOffering.id, "
            "Loan.lender_id == LoanOffering.lender_id"
            ")"
        ),
    )

    installments = db.relationship(
        "Installment",
        back_populates="loan",
        cascade="all, delete-orphan",
        order_by="Installment.installment_number",
    )

    disbursement = db.relationship(
        "Disbursement",
        back_populates="loan",
        uselist=False,
    )

    payments = db.relationship(
        "Payment",
        back_populates="loan",
    )

    def __repr__(self):
        return f"<Loan id={self.id} status={self.status}>"