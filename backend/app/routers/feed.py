"""Feed router: feed left, and feed given to the birds. Feed is bought by recording a feed expense."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FeedUsage, User
from app.permissions import EVENTS_VOID_ALL, EXPENSES_READ, FEED_GIVE, has_permission
from app.routers.settings import get_or_create_settings
from app.schemas import FeedStatusResponse, FeedUsageCreate
from app.security import entry_date, get_business_date, get_user_permissions, require_permission
from app.services.audit import record_audit
from app.services.feed import KG_PER_BAG, assert_feed_not_negative, feed_stock_kg, lock_feed
from app.services.payments import check_day_not_locked

router = APIRouter(prefix="/feed", tags=["feed"])


def _status(db: Session) -> FeedStatusResponse:
    given_today = db.scalar(
        select(func.sum(FeedUsage.kg)).where(
            FeedUsage.voided.is_(False), FeedUsage.business_date == get_business_date()
        )
    )
    return FeedStatusResponse(
        kg_per_bag=KG_PER_BAG, stock_kg=feed_stock_kg(db), given_today_kg=given_today or 0
    )


@router.get("", response_model=FeedStatusResponse)
def get_feed(
    current_user: User = Depends(require_permission(FEED_GIVE, EXPENSES_READ)),
    db: Session = Depends(get_db),
):
    return _status(db)


@router.post("/usage", response_model=FeedStatusResponse, status_code=201)
def give_feed(
    payload: FeedUsageCreate,
    current_user: User = Depends(require_permission(FEED_GIVE)),
    db: Session = Depends(get_db),
):
    """Records feed given. Money is untouched: it left when the feed was bought."""
    day = entry_date(current_user, payload.business_date)
    check_day_not_locked(db, day)
    get_or_create_settings(db)
    lock_feed(db)
    usage = FeedUsage(kg=payload.kg, note=payload.note, business_date=day, created_by=current_user.id)
    db.add(usage)
    db.flush()
    assert_feed_not_negative(db)
    record_audit(
        db, current_user.id, "feed.give", "feed_usage", str(usage.id), new_value={"kg": str(usage.kg), "date": str(day)}
    )
    db.commit()
    return _status(db)


@router.post("/usage/{usage_id}/void", response_model=FeedStatusResponse)
def cancel_feed_given(
    usage_id: int,
    current_user: User = Depends(require_permission(FEED_GIVE, EVENTS_VOID_ALL)),
    db: Session = Depends(get_db),
):
    """Puts the feed back in stock. Workers can only cancel what they recorded today."""
    usage = db.get(FeedUsage, usage_id, with_for_update=True)
    can_void_all = has_permission(get_user_permissions(current_user), EVENTS_VOID_ALL)
    if not usage or usage.voided or (not can_void_all and usage.created_by != current_user.id):
        raise HTTPException(status_code=404, detail="Feed record not found")
    if not can_void_all and usage.business_date != get_business_date():
        raise HTTPException(status_code=403, detail="Can only cancel feed recorded today")
    check_day_not_locked(db, usage.business_date)
    usage.voided = True
    usage.voided_by = current_user.id
    usage.voided_at = datetime.now(timezone.utc)
    record_audit(
        db, current_user.id, "feed.void", "feed_usage", str(usage.id), {"voided": False}, {"voided": True}
    )
    db.commit()
    return _status(db)
