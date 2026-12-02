"""Add actual_received_eggs and has_manual_adjustments to daily_closings.

Revision ID: 007_add_manual_day_adjustments
Revises: 006_add_closing_actuals
Create Date: 2026-12-02 12:50:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '007_add_manual_day_adjustments'
down_revision: Union[str, Sequence[str], None] = '006_add_closing_actuals'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('daily_closings', sa.Column('actual_received_eggs', sa.Integer(), nullable=True))
    op.add_column(
        'daily_closings',
        sa.Column('has_manual_adjustments', sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column('daily_closings', 'has_manual_adjustments')
    op.drop_column('daily_closings', 'actual_received_eggs')

