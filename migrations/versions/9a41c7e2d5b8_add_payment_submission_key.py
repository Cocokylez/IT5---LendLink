"""Add payment submission key

Revision ID: 9a41c7e2d5b8
Revises: 7eff00ac6780
Create Date: 2026-12-12 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '9a41c7e2d5b8'
down_revision = '7eff00ac6780'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.add_column(sa.Column('submission_key', sa.String(length=64), nullable=True))
        batch_op.create_unique_constraint('uq_payments_submission_key', ['submission_key'])


def downgrade():
    with op.batch_alter_table('payments', schema=None) as batch_op:
        batch_op.drop_constraint('uq_payments_submission_key', type_='unique')
        batch_op.drop_column('submission_key')