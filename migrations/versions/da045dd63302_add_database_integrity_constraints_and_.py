
"""add database integrity constraints and payment reversals

Revision ID: da045dd63302
Revises: d98452e3955f
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "da045dd63302"
down_revision = "d98452e3955f"
branch_labels = None
depends_on = None


def upgrade():
    # Preflight: verify existing allocation relationships before DDL.
    bind = op.get_bind()

    invalid_allocations = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM payment_allocations AS pa
        LEFT JOIN payments AS p ON p.id = pa.payment_id
        LEFT JOIN installments AS i ON i.id = pa.installment_id
        WHERE p.id IS NULL
           OR i.id IS NULL
           OR p.loan_id <> i.loan_id
    """)).scalar_one()

    if invalid_allocations:
        raise RuntimeError(
            "Existing payment allocations contain invalid loan relationships."
        )

    # 1. Add composite unique keys required by the allocation foreign keys.
    op.create_unique_constraint(
        "uq_installments_id_loan",
        "installments",
        ["id", "loan_id"],
    )

    op.create_unique_constraint(
        "uq_payments_id_loan",
        "payments",
        ["id", "loan_id"],
    )

    # 2. Add loan_id as nullable first, then backfill it from each payment.
    op.add_column(
        "payment_allocations",
        sa.Column("loan_id", sa.Integer(), nullable=True),
    )

    op.execute("""
        UPDATE payment_allocations AS pa
        JOIN payments AS p ON p.id = pa.payment_id
        SET pa.loan_id = p.loan_id
    """)

    # Validate the backfilled loan IDs before enforcing NOT NULL
    bind = op.get_bind()

    missing_loan_ids = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM payment_allocations
        WHERE loan_id IS NULL
    """)).scalar_one()

    mismatched_loans = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM payment_allocations AS pa
        JOIN installments AS i ON i.id = pa.installment_id
        WHERE pa.loan_id <> i.loan_id
    """)).scalar_one()

    if missing_loan_ids or mismatched_loans:
        raise RuntimeError(
            "Payment allocation loan validation failed. "
            "Migration stopped before adding composite foreign keys."
        )


    op.alter_column(
        "payment_allocations",
        "loan_id",
        existing_type=sa.Integer(),
        nullable=False,
    )

    op.create_index(
        "ix_payment_allocations_loan_id",
        "payment_allocations",
        ["loan_id"],
        unique=False,
    )

    # 3. Replace simple foreign keys with same-loan composite foreign keys.
    op.drop_constraint(
        "payment_allocations_ibfk_2",
        "payment_allocations",
        type_="foreignkey",
    )
    op.drop_constraint(
        "payment_allocations_ibfk_1",
        "payment_allocations",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "fk_payment_allocations_installment_loan",
        "payment_allocations",
        "installments",
        ["installment_id", "loan_id"],
        ["id", "loan_id"],
    )

    op.create_foreign_key(
        "fk_payment_allocations_payment_loan",
        "payment_allocations",
        "payments",
        ["payment_id", "loan_id"],
        ["id", "loan_id"],
    )

    # 4. Add payment reversal records.
    op.create_table(
        "payment_reversals",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("reversed_by_user_id", sa.Integer(), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reversed_by_user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payment_id"),
    )

    # 5. Add approved CHECK constraints.
    op.create_check_constraint(
        "ck_users_valid_role",
        "users",
        "role IN ('borrower', 'owner')",
    )

    op.create_check_constraint(
        "ck_loans_principal_positive",
        "loans",
        "principal > 0",
    )
    op.create_check_constraint(
        "ck_loans_interest_nonnegative",
        "loans",
        "monthly_interest_rate >= 0",
    )
    op.create_check_constraint(
        "ck_loans_term_positive",
        "loans",
        "term_months > 0",
    )
    op.create_check_constraint(
        "ck_loans_valid_status",
        "loans",
        "status IN ('pending', 'approved', 'rejected', 'active', 'completed')",
    )

    op.create_check_constraint(
        "ck_installments_number_positive",
        "installments",
        "installment_number > 0",
    )
    op.create_check_constraint(
        "ck_installments_amount_due_positive",
        "installments",
        "amount_due > 0",
    )
    op.create_check_constraint(
        "ck_installments_amount_paid_nonnegative",
        "installments",
        "amount_paid >= 0",
    )
    op.create_check_constraint(
        "ck_installments_amount_paid_lte_due",
        "installments",
        "amount_paid <= amount_due",
    )
    op.create_check_constraint(
        "ck_installments_valid_status",
        "installments",
        "status IN ('upcoming', 'pending', 'overdue', 'paid')",
    )

    op.create_check_constraint(
        "ck_payments_amount_positive",
        "payments",
        "amount > 0",
    )
    op.create_check_constraint(
        "ck_disbursements_amount_positive",
        "disbursements",
        "amount > 0",
    )
    op.create_check_constraint(
        "ck_payment_allocations_amount_positive",
        "payment_allocations",
        "amount > 0",
    )

    # 6. Protect every original payment from deletion.
    op.execute("""
        CREATE TRIGGER trg_payments_prevent_delete
        BEFORE DELETE ON payments
        FOR EACH ROW
        SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = 'Payments cannot be deleted; use a reversal.'
    """)


def downgrade():
    # Refuse to downgrade if doing so would delete reversal history.
    bind = op.get_bind()

    reversal_count = bind.execute(sa.text("""
        SELECT COUNT(*) FROM payment_reversals
    """)).scalar_one()

    if reversal_count:
        raise RuntimeError(
            "Cannot downgrade: payment reversal records exist. "
            "Preserve financial history."
        )

    # Remove payment deletion protection first.
    op.execute("DROP TRIGGER IF EXISTS trg_payments_prevent_delete")

    # Remove CHECK constraints.
    op.drop_constraint(
        "ck_payment_allocations_amount_positive",
        "payment_allocations",
        type_="check",
    )
    op.drop_constraint(
        "ck_disbursements_amount_positive",
        "disbursements",
        type_="check",
    )
    op.drop_constraint(
        "ck_payments_amount_positive",
        "payments",
        type_="check",
    )

    for name in (
        "ck_installments_valid_status",
        "ck_installments_amount_paid_lte_due",
        "ck_installments_amount_paid_nonnegative",
        "ck_installments_amount_due_positive",
        "ck_installments_number_positive",
    ):
        op.drop_constraint(name, "installments", type_="check")

    for name in (
        "ck_loans_valid_status",
        "ck_loans_term_positive",
        "ck_loans_interest_nonnegative",
        "ck_loans_principal_positive",
    ):
        op.drop_constraint(name, "loans", type_="check")

    op.drop_constraint(
        "ck_users_valid_role",
        "users",
        type_="check",
    )

    # Remove reversal records.
    op.drop_table("payment_reversals")

    # Restore the original allocation foreign keys.
    op.drop_constraint(
        "fk_payment_allocations_payment_loan",
        "payment_allocations",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_payment_allocations_installment_loan",
        "payment_allocations",
        type_="foreignkey",
    )

    op.create_foreign_key(
        "payment_allocations_ibfk_1",
        "payment_allocations",
        "installments",
        ["installment_id"],
        ["id"],
    )
    op.create_foreign_key(
        "payment_allocations_ibfk_2",
        "payment_allocations",
        "payments",
        ["payment_id"],
        ["id"],
    )

    op.drop_index(
        "ix_payment_allocations_loan_id",
        table_name="payment_allocations",
    )

    op.drop_column("payment_allocations", "loan_id")

    # Remove composite unique keys.
    op.drop_constraint(
        "uq_payments_id_loan",
        "payments",
        type_="unique",
    )
    op.drop_constraint(
        "uq_installments_id_loan",
        "installments",
        type_="unique",
    )
