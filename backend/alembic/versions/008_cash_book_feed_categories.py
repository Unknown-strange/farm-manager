"""Add cash book, feed stock and expense categories.

Every step checks first, because the app also creates missing tables and columns at startup.
Existing money becomes physical cash through the column default.

Revision ID: 008_cash_book_feed_categories
Revises: 007_add_manual_day_adjustments
Create Date: 2026-12-28 12:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '008_cash_book_feed_categories'
down_revision: Union[str, Sequence[str], None] = '007_add_manual_day_adjustments'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

METHOD = dict(type_=sa.Text(), nullable=False, server_default='physical')
MONEY = sa.Numeric(12, 2)
# Columns from earlier versions that only the app's startup ever added; kept on downgrade
STARTUP_ONLY_COLUMNS = [
    ('egg_events', 'amount_paid', dict(type_=MONEY, nullable=True)),
    ('expenses', 'is_borrowed', dict(type_=sa.Boolean(), nullable=False, server_default=sa.false())),
    ('expenses', 'paid', dict(type_=sa.Boolean(), nullable=False, server_default=sa.true())),
    ('expenses', 'amount_paid', dict(type_=MONEY, nullable=True)),
    ('expenses', 'paid_by', dict(type_=sa.BigInteger(), nullable=True)),
    ('expenses', 'paid_at', dict(type_=sa.DateTime(timezone=True), nullable=True)),
]
COLUMNS = [
    ('egg_events', 'payment_method', METHOD),
    ('expenses', 'payment_method', METHOD),
    ('debt_payments', 'payment_method', METHOD),
    ('expenses', 'feed_kg', dict(type_=MONEY, nullable=True)),
    ('settings', 'beginning_feed_kg', dict(type_=MONEY, nullable=False, server_default='0')),
    ('daily_closings', 'counted_physical', dict(type_=MONEY, nullable=True)),
    ('daily_closings', 'counted_ecash', dict(type_=MONEY, nullable=True)),
]


def _void_and_author_columns():
    return [
        sa.Column('created_by', sa.BigInteger(), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('voided', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('voided_by', sa.BigInteger(), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())

    # debt_payments has only ever been created by the app at startup
    if 'debt_payments' not in tables:
        op.create_table(
            'debt_payments',
            sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column('event_id', sa.BigInteger(), sa.ForeignKey('egg_events.id'), nullable=True, index=True),
            sa.Column('expense_id', sa.BigInteger(), sa.ForeignKey('expenses.id'), nullable=True, index=True),
            sa.Column('amount', MONEY, nullable=False),
            sa.Column('payment_method', sa.Text(), nullable=False, server_default='physical'),
            sa.Column('payment_date', sa.Date(), nullable=False, index=True),
            sa.Column('note', sa.Text(), nullable=True),
            sa.Column('created_by', sa.BigInteger(), sa.ForeignKey('users.id'), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    insp = sa.inspect(op.get_bind())
    for table, name, spec in STARTUP_ONLY_COLUMNS + COLUMNS:
        if name not in {c['name'] for c in insp.get_columns(table)}:
            op.add_column(table, sa.Column(name, **spec))

    if any(c['name'] == 'check_expense_category' for c in insp.get_check_constraints('expenses')):
        op.drop_constraint('check_expense_category', 'expenses', type_='check')

    if 'expense_categories' not in tables:
        categories = op.create_table(
            'expense_categories',
            sa.Column('slug', sa.Text(), primary_key=True),
            sa.Column('name', sa.Text(), nullable=False),
            sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        )
        op.bulk_insert(categories, [
            {'slug': 'feed', 'name': 'Feed', 'is_active': True},
            {'slug': 'crates', 'name': 'Crates', 'is_active': True},
            {'slug': 'other', 'name': 'Other', 'is_active': True},
        ])

    if 'cash_movements' not in tables:
        op.create_table(
            'cash_movements',
            sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column('kind', sa.Text(), nullable=False),
            sa.Column('from_method', sa.Text(), nullable=True),
            sa.Column('to_method', sa.Text(), nullable=True),
            sa.Column('amount', MONEY, nullable=False),
            sa.Column('note', sa.Text(), nullable=True),
            sa.Column('business_date', sa.Date(), nullable=False, index=True),
            sa.Column('closing_date', sa.Date(), nullable=True),
            *_void_and_author_columns(),
            sa.CheckConstraint(
                "kind IN ('owner_in', 'owner_out', 'other_income', 'transfer', 'correction')",
                name='check_cash_movement_kind',
            ),
            sa.CheckConstraint('amount > 0', name='check_cash_movement_amount_positive'),
            sa.CheckConstraint(
                '(from_method IS NOT NULL OR to_method IS NOT NULL) AND '
                '(from_method IS NULL OR to_method IS NULL OR from_method <> to_method)',
                name='check_cash_movement_methods',
            ),
        )

    if 'feed_usage' not in tables:
        op.create_table(
            'feed_usage',
            sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column('kg', MONEY, nullable=False),
            sa.Column('note', sa.Text(), nullable=True),
            sa.Column('business_date', sa.Date(), nullable=False, index=True),
            *_void_and_author_columns(),
            sa.CheckConstraint('kg > 0', name='check_feed_usage_positive'),
        )


def downgrade() -> None:
    # Custom categories do not fit the old fixed list, so its constraint is not restored.
    # debt_payments existed before this revision, so it is kept.
    op.drop_table('feed_usage')
    op.drop_table('cash_movements')
    op.drop_table('expense_categories')
    for table, name, _ in reversed(COLUMNS):
        op.drop_column(table, name)
