"""SQLAlchemy 2.0 ORM models corresponding to DATABASE_FLOW.md."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    username: Mapped[str] = mapped_column(Text, nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    permissions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint("role IN ('admin', 'staff')", name="check_user_role"),
    )


class EggEvent(Base):
    __tablename__ = "egg_events"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(Text, nullable=False)
    eggs: Mapped[int] = mapped_column(Integer, nullable=False)
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    is_borrowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    amount_paid: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True, default=None)
    paid_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_method: Mapped[str] = mapped_column(Text, nullable=False, default="physical", server_default="physical")
    exclude_from_stock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voided_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped["User"] = relationship("User", foreign_keys=[user_id])
    voider: Mapped[Optional["User"]] = relationship("User", foreign_keys=[voided_by])
    payer: Mapped[Optional["User"]] = relationship("User", foreign_keys=[paid_by])
    payments: Mapped[list["DebtPayment"]] = relationship("DebtPayment", back_populates="event", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("type IN ('received', 'sold', 'cracked')", name="check_event_type"),
        CheckConstraint("eggs >= 0", name="check_event_eggs_positive"),
        CheckConstraint("amount IS NULL OR amount >= 0", name="check_event_amount_positive"),
        CheckConstraint("type = 'sold' OR amount IS NULL", name="check_event_sold_amount"),
        Index("ix_egg_events_business_date_type", "business_date", "type"),
        Index("ix_egg_events_user_business_date", "user_id", "business_date"),
    )


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_borrowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    paid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    amount_paid: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True, default=None)
    paid_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    payment_method: Mapped[str] = mapped_column(Text, nullable=False, default="physical", server_default="physical")
    # Feed bought with this expense; NULL for non-feed and for purchases made before feed was tracked
    feed_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voided_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    creator: Mapped["User"] = relationship("User", foreign_keys=[created_by])
    voider: Mapped[Optional["User"]] = relationship("User", foreign_keys=[voided_by])
    payer: Mapped[Optional["User"]] = relationship("User", foreign_keys=[paid_by])
    payments: Mapped[list["DebtPayment"]] = relationship("DebtPayment", back_populates="expense", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("amount >= 0", name="check_expense_amount_positive"),
        Index("ix_expenses_business_date_category", "business_date", "category"),
        Index("ix_expenses_created_by_business_date", "created_by", "business_date"),
    )


class DailyClosing(Base):
    __tablename__ = "daily_closings"

    business_date: Mapped[date] = mapped_column(Date, primary_key=True)
    opening_override: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    closing_eggs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    counted_eggs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Reconciled actual figures (NULL = no override, use computed/recorded value)
    actual_received_eggs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    actual_revenue: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    actual_expenses: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    actual_sold_eggs: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    has_manual_adjustments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    counted_physical: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    counted_ecash: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    locked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    closed_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    closer: Mapped[Optional["User"]] = relationship("User", foreign_keys=[closed_by])


class Setting(Base):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    eggs_per_crate: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    currency: Mapped[str] = mapped_column(Text, nullable=False, default="GH₵")
    beginning_eggs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    beginning_money: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    beginning_feed_kg: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0"
    )

    __table_args__ = (
        CheckConstraint("id = 1", name="check_settings_single_row"),
        CheckConstraint("eggs_per_crate > 0", name="check_eggs_per_crate_positive"),
    )


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    table_name: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    record_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    old_value: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    new_value: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("ix_audit_log_table_record", "table_name", "record_id"),
        Index("ix_audit_log_at", "at"),
    )


class DebtPayment(Base):
    __tablename__ = "debt_payments"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    event_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("egg_events.id"), nullable=True, index=True)
    expense_id: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("expenses.id"), nullable=True, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_method: Mapped[str] = mapped_column(Text, nullable=False, default="physical", server_default="physical")
    payment_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    event: Mapped[Optional["EggEvent"]] = relationship("EggEvent", back_populates="payments")
    expense: Mapped[Optional["Expense"]] = relationship("Expense", back_populates="payments")
    creator: Mapped[Optional["User"]] = relationship("User", foreign_keys=[created_by])


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"

    slug: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


DEFAULT_EXPENSE_CATEGORIES = [
    {"slug": "feed", "name": "Feed", "is_active": True},
    {"slug": "crates", "name": "Crates", "is_active": True},
    {"slug": "other", "name": "Other", "is_active": True},
]


@event.listens_for(ExpenseCategory.__table__, "after_create")
def _add_default_categories(table, connection, **_):
    connection.execute(table.insert(), DEFAULT_EXPENSE_CATEGORIES)


class CashMovement(Base):
    """Money moved outside sales and expenses. Only from_method: out. Only to_method: in. Both: transfer."""

    __tablename__ = "cash_movements"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    from_method: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    to_method: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # Set on corrections made by counting money at day close, so unlocking can reverse them
    closing_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voided_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "kind IN ('owner_in', 'owner_out', 'other_income', 'transfer', 'correction')", name="check_cash_movement_kind"
        ),
        CheckConstraint("amount > 0", name="check_cash_movement_amount_positive"),
        CheckConstraint(
            "(from_method IS NOT NULL OR to_method IS NOT NULL) AND (from_method IS NULL OR to_method IS NULL OR from_method <> to_method)",
            name="check_cash_movement_methods",
        ),
    )


class FeedUsage(Base):
    __tablename__ = "feed_usage"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    business_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    voided: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    voided_by: Mapped[Optional[int]] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=True)
    voided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    creator: Mapped["User"] = relationship("User", foreign_keys=[created_by])

    __table_args__ = (CheckConstraint("kg > 0", name="check_feed_usage_positive"),)
