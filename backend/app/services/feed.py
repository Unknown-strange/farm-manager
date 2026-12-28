"""Feed stock, kept in kilograms. Feed left = starting feed + bought - given."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Expense, FeedUsage, Setting

KG_PER_BAG = 50


def feed_moved_kg(db: Session) -> Decimal:
    """Feed bought minus feed given."""
    bought = db.scalar(select(func.sum(Expense.feed_kg)).where(Expense.voided.is_(False)))
    given = db.scalar(select(func.sum(FeedUsage.kg)).where(FeedUsage.voided.is_(False)))
    return Decimal(str(bought or 0)) - Decimal(str(given or 0))


def feed_stock_kg(db: Session) -> Decimal:
    beginning = db.scalar(select(Setting.beginning_feed_kg).where(Setting.id == 1))
    return Decimal(str(beginning or 0)) + feed_moved_kg(db)


def lock_feed(db: Session) -> None:
    """Serialises changes to feed stock so two people cannot both take the last bag."""
    db.execute(select(Setting.id).where(Setting.id == 1).with_for_update())


def assert_feed_not_negative(db: Session) -> None:
    """Call after a flushed change that lowers feed stock; the caller holds `lock_feed`."""
    stock = feed_stock_kg(db)
    if stock < 0:
        raise HTTPException(
            status_code=400,
            detail={"detail": f"Not enough feed: you are {-stock.normalize():f} kg short", "code": "FEED_NEGATIVE"},
        )
