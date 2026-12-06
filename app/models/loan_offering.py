from datetime import datetime, timezone

from app.extensions import db


class LoanOffering(db.Model):
    __tablename__ = "loan_offerings"

    id = db.Column(db.Integer, primary_key=True)

    lender_id = db.Column(
        db.Integer,
        db.ForeignKey("lenders.id"),
        nullable=False,
        index=True,
    )

    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=True)

    # Loan amount limits
    minimum_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
    )

    maximum_amount = db.Column(
        db.Numeric(12, 2),
        nullable=False,
    )

    # Flat monthly interest rate
    monthly_interest_rate = db.Column(
        db.Numeric(7, 4),
        nullable=False,
    )

    # Repayment term limits
    minimum_term_months = db.Column(
        db.Integer,
        nullable=False,
    )

    maximum_term_months = db.Column(
        db.Integer,
        nullable=False,
    )

    # Availability
    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
    )

    # Timestamps
    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    # Database constraints
    __table_args__ = (
        db.CheckConstraint(
            "minimum_amount > 0",
            name="ck_loan_offerings_min_amount_positive",
        ),
        db.CheckConstraint(
            "maximum_amount >= minimum_amount",
            name="ck_loan_offerings_valid_amount_range",
        ),
        db.CheckConstraint(
            "monthly_interest_rate >= 0",
            name="ck_loan_offerings_interest_nonnegative",
        ),
        db.CheckConstraint(
            "minimum_term_months > 0",
            name="ck_loan_offerings_min_term_positive",
        ),
        db.CheckConstraint(
            "maximum_term_months >= minimum_term_months",
            name="ck_loan_offerings_valid_term_range",
        ),
        db.UniqueConstraint(
            "id",
            "lender_id",
            name="uq_loan_offerings_id_lender_id",
        ),
    )

    # Relationships
    lender = db.relationship(
        "Lender",
        back_populates="loan_offerings",
    )

    def __repr__(self):
        return (
            f"<LoanOffering id={self.id} "
            f"name={self.name} active={self.is_active}>"
        )