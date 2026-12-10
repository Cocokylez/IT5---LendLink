"""add administrator role and lender registration review

Revision ID: 7eff00ac6780
Revises: 3c6a5bf8e96c
Create Date: 2026-12-10 22:40:34.255520

"""

from alembic import op
import sqlalchemy as sa


revision = "7eff00ac6780"
down_revision = "3c6a5bf8e96c"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()

    # Validate existing user roles before schema changes.
    invalid_roles = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM users
        WHERE role IS NULL
           OR role NOT IN ('borrower', 'owner')
    """)).scalar_one()

    if invalid_roles:
        raise RuntimeError(
            "Migration stopped: invalid existing user roles."
        )

    # Validate existing lender statuses.
    invalid_statuses = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM lenders
        WHERE status IS NULL
           OR status NOT IN ('pending', 'approved', 'rejected')
    """)).scalar_one()

    if invalid_statuses:
        raise RuntimeError(
            "Migration stopped: invalid existing lender statuses."
        )

    # Replace the user role constraint.
    op.drop_constraint(
        "ck_users_valid_role",
        "users",
        type_="check",
    )

    op.create_check_constraint(
        "ck_users_valid_role",
        "users",
        "role IN ('borrower', 'owner', 'admin')",
    )

    # Add lender registration review fields.
    op.add_column(
        "lenders",
        sa.Column(
            "reviewed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.add_column(
        "lenders",
        sa.Column(
            "reviewed_by_user_id",
            sa.Integer(),
            nullable=True,
        ),
    )

    op.add_column(
        "lenders",
        sa.Column(
            "rejection_reason",
            sa.Text(),
            nullable=True,
        ),
    )

    # Preserve the reviewing administrator reference.
    op.create_foreign_key(
        "fk_lenders_reviewed_by_user",
        "lenders",
        "users",
        ["reviewed_by_user_id"],
        ["id"],
    )

    # Restrict lender registration statuses.
    op.create_check_constraint(
        "ck_lenders_valid_status",
        "lenders",
        "status IN ('pending', 'approved', 'rejected')",
    )


def downgrade():
    bind = op.get_bind()

    # Do not downgrade while administrator accounts exist.
    admin_count = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM users
        WHERE role = 'admin'
    """)).scalar_one()

    if admin_count:
        raise RuntimeError(
            "Cannot downgrade: administrator accounts exist."
        )

    # Do not silently discard registration review history.
    review_count = bind.execute(sa.text("""
        SELECT COUNT(*)
        FROM lenders
        WHERE reviewed_at IS NOT NULL
           OR reviewed_by_user_id IS NOT NULL
           OR rejection_reason IS NOT NULL
    """)).scalar_one()

    if review_count:
        raise RuntimeError(
            "Cannot downgrade: lender review history exists."
        )

    op.drop_constraint(
        "ck_lenders_valid_status",
        "lenders",
        type_="check",
    )

    op.drop_constraint(
        "fk_lenders_reviewed_by_user",
        "lenders",
        type_="foreignkey",
    )

    op.drop_column("lenders", "rejection_reason")
    op.drop_column("lenders", "reviewed_by_user_id")
    op.drop_column("lenders", "reviewed_at")

    # Restore the original user role constraint.
    op.drop_constraint(
        "ck_users_valid_role",
        "users",
        type_="check",
    )

    op.create_check_constraint(
        "ck_users_valid_role",
        "users",
        "role IN ('borrower', 'owner')",
    )