"""Daily closings router: reconciliation, end-of-day counts, and locking days."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CashMovement, DailyClosing, EggEvent, Expense, FeedUsage, User
from app.permissions import CLOSINGS_MANAGE, has_permission
from app.schemas import CloseDayRequest, ClosingDays, ClosingResponse, ManualDayAdjustmentsRequest
from app.security import business_now, entry_date, get_current_user, get_user_permissions, require_permission
from app.services.audit import record_audit
from app.services.book import calculate_daily_book
from app.services.cashbook import PHYSICAL, ZERO, CashBalances, add_count_corrections

router = APIRouter(prefix="/closings", tags=["closings"])

# From this hour the home page reminds people to reconcile the day
REMINDER_HOUR = 20


def _check_can_enter_for(user: User, target_date: date) -> None:
    if entry_date(user, target_date) != target_date:
        raise HTTPException(status_code=403, detail="Only an admin can enter records for another day")


def _count_corrections(db: Session, target_date: date) -> List[CashMovement]:
    return list(
        db.scalars(
            select(CashMovement).where(CashMovement.closing_date == target_date, CashMovement.voided.is_(False))
        )
    )


def _expected_money(db: Session, target_date: date) -> Tuple[Decimal, Decimal]:
    """(physical, ecash) the book expected before the day's own count corrected it."""
    physical, ecash = CashBalances(db).at(target_date)
    for c in _count_corrections(db, target_date):
        change = c.amount if c.to_method else -c.amount
        if (c.to_method or c.from_method) == PHYSICAL:
            physical -= change
        else:
            ecash -= change
    return physical, ecash


def _reverse_count(db: Session, target_date: date, user: User) -> None:
    for c in _count_corrections(db, target_date):
        c.voided = True
        c.voided_by = user.id
        c.voided_at = datetime.now(timezone.utc)
    db.flush()


def _serialize_closing(db: Session, target_date: date, closing: Optional[DailyClosing], book: Dict[str, Any]) -> ClosingResponse:
    computed_closing = book.get("computed_closing", book["closing"])
    counted = closing.counted_eggs if closing else None
    diff = (counted - computed_closing) if counted is not None else None

    expected_physical, expected_ecash = _expected_money(db, target_date)

    return ClosingResponse(
        business_date=target_date,
        opening_override=closing.opening_override if closing else None,
        closing_eggs=computed_closing,
        counted_eggs=counted,
        difference_eggs=diff,
        counted_physical=closing.counted_physical if closing else None,
        counted_ecash=closing.counted_ecash if closing else None,
        expected_physical=expected_physical,
        expected_ecash=expected_ecash,
        actual_received_eggs=closing.actual_received_eggs if closing else None,
        actual_revenue=closing.actual_revenue if closing else None,
        actual_expenses=closing.actual_expenses if closing else None,
        actual_sold_eggs=closing.actual_sold_eggs if closing else None,
        recorded_received_eggs=book.get("recorded_gotten"),
        recorded_revenue=book.get("recorded_revenue"),
        recorded_expenses=book.get("recorded_expenses"),
        recorded_sold_eggs=book.get("recorded_sold"),
        has_manual_adjustments=bool(closing.has_manual_adjustments) if closing else False,
        locked=closing.locked if closing else False,
        closed_by=closing.closed_by if closing else None,
        closed_at=closing.closed_at if closing else None,
    )


def _has_records(db: Session, day: date) -> bool:
    return any(
        db.scalar(select(model.id).where(model.business_date == day, model.voided.is_(False)).limit(1))
        for model in (EggEvent, Expense, FeedUsage, CashMovement)
    )


@router.get("", response_model=ClosingDays)
def get_closing_days(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Which days are reconciled (everybody sees that on their records), and which ones to remind this person about."""
    reconciled = list(
        db.scalars(
            select(DailyClosing.business_date)
            .where(DailyClosing.locked.is_(True))
            .order_by(DailyClosing.business_date.desc())
        )
    )
    due = []
    if has_permission(get_user_permissions(current_user), CLOSINGS_MANAGE):
        now = business_now()
        today, yesterday = now.date(), now.date() - timedelta(days=1)
        # Only an admin can still reconcile a day that was missed
        if current_user.role == "admin" and yesterday not in reconciled and _has_records(db, yesterday):
            due.append(yesterday)
        if now.hour >= REMINDER_HOUR and today not in reconciled:
            due.append(today)
    return ClosingDays(reconciled=reconciled, due=due)


@router.get("/{target_date}", response_model=ClosingResponse)
def get_closing_info(
    target_date: date,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Returns computed closing stock and current reconciliation status for a date."""
    book = calculate_daily_book(db, target_date)
    closing = db.get(DailyClosing, target_date)
    return _serialize_closing(db, target_date, closing, book)


@router.post("/{target_date}", response_model=ClosingResponse)
def close_day(
    target_date: date,
    payload: CloseDayRequest,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Submits physical egg count, records reconciliation difference, and locks the business date."""
    _check_can_enter_for(current_user, target_date)
    book = calculate_daily_book(db, target_date)
    computed_closing = book.get("computed_closing", book["closing"])

    closing = db.get(DailyClosing, target_date)
    if not closing:
        closing = DailyClosing(business_date=target_date)
        db.add(closing)

    if payload.opening_override is not None:
        closing.opening_override = payload.opening_override

    closing.closing_eggs = computed_closing
    closing.counted_eggs = payload.counted_eggs
    # Overrides entered in the past stay unless this request changes them
    for field in ("actual_received_eggs", "actual_revenue", "actual_expenses", "actual_sold_eggs"):
        if field in payload.model_fields_set:
            setattr(closing, field, getattr(payload, field))
    closing.locked = True
    closing.closed_by = current_user.id
    closing.closed_at = datetime.now(timezone.utc)
    db.flush()

    # Counting again replaces the previous count
    _reverse_count(db, target_date, current_user)
    closing.counted_physical = payload.counted_physical
    closing.counted_ecash = payload.counted_ecash
    physical, ecash = CashBalances(db).at(target_date)
    add_count_corrections(
        db,
        target_date,
        (
            payload.counted_physical - physical if payload.counted_physical is not None else ZERO,
            payload.counted_ecash - ecash if payload.counted_ecash is not None else ZERO,
        ),
        current_user.id,
        "Difference found when closing the day",
        closing_date=target_date,
    )

    record_audit(
        db=db,
        user_id=current_user.id,
        action="day.close",
        table_name="daily_closings",
        record_id=str(target_date),
        new_value={
            "closing_eggs": computed_closing,
            "counted_eggs": payload.counted_eggs,
            "counted_physical": str(payload.counted_physical) if payload.counted_physical is not None else None,
            "counted_ecash": str(payload.counted_ecash) if payload.counted_ecash is not None else None,
            "actual_received_eggs": closing.actual_received_eggs,
            "actual_revenue": str(payload.actual_revenue) if payload.actual_revenue is not None else None,
            "actual_expenses": str(payload.actual_expenses) if payload.actual_expenses is not None else None,
            "actual_sold_eggs": payload.actual_sold_eggs,
            "difference": payload.counted_eggs - computed_closing,
            "locked": True,
        },
    )
    db.commit()
    db.refresh(closing)

    refreshed_book = calculate_daily_book(db, target_date)
    return _serialize_closing(db, target_date, closing, refreshed_book)


@router.post("/{target_date}/unlock", response_model=ClosingResponse)
def unlock_day(
    target_date: date,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Unlocks a previously locked day so numbers or entries can be re-adjusted."""
    closing = db.get(DailyClosing, target_date)
    if not closing:
        raise HTTPException(status_code=404, detail="No closing record found for this date")

    closing.locked = False
    _reverse_count(db, target_date, current_user)
    record_audit(
        db=db,
        user_id=current_user.id,
        action="day.unlock",
        table_name="daily_closings",
        record_id=str(target_date),
        new_value={"locked": False},
    )
    db.commit()
    db.refresh(closing)

    book = calculate_daily_book(db, target_date)
    return _serialize_closing(db, target_date, closing, book)


@router.put("/{target_date}/adjustments", response_model=ClosingResponse)
def save_manual_day_adjustments(
    target_date: date,
    payload: ManualDayAdjustmentsRequest,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Saves manual per-day overrides for received eggs, sold eggs, and expenses without requiring a day lock."""
    _check_can_enter_for(current_user, target_date)
    closing = db.get(DailyClosing, target_date)
    if not closing:
        closing = DailyClosing(business_date=target_date)
        db.add(closing)

    old_value = {
        "actual_received_eggs": closing.actual_received_eggs,
        "actual_sold_eggs": closing.actual_sold_eggs,
        "actual_expenses": str(closing.actual_expenses) if closing.actual_expenses is not None else None,
        "has_manual_adjustments": bool(closing.has_manual_adjustments),
    }

    closing.actual_received_eggs = payload.actual_received_eggs
    closing.actual_sold_eggs = payload.actual_sold_eggs
    closing.actual_expenses = payload.actual_expenses
    closing.has_manual_adjustments = any(
        v is not None
        for v in (payload.actual_received_eggs, payload.actual_sold_eggs, payload.actual_expenses)
    )

    record_audit(
        db=db,
        user_id=current_user.id,
        action="day.manual_adjust",
        table_name="daily_closings",
        record_id=str(target_date),
        old_value=old_value,
        new_value={
            "actual_received_eggs": closing.actual_received_eggs,
            "actual_sold_eggs": closing.actual_sold_eggs,
            "actual_expenses": str(closing.actual_expenses) if closing.actual_expenses is not None else None,
            "has_manual_adjustments": closing.has_manual_adjustments,
        },
    )
    db.commit()
    db.refresh(closing)

    book = calculate_daily_book(db, target_date)
    return _serialize_closing(db, target_date, closing, book)


@router.delete("/{target_date}/adjustments", response_model=ClosingResponse)
def reset_manual_day_adjustments(
    target_date: date,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Clears manual per-day overrides for received eggs, sold eggs, and expenses, reverting to recorded entries."""
    closing = db.get(DailyClosing, target_date)
    if closing:
        old_value = {
            "actual_received_eggs": closing.actual_received_eggs,
            "actual_sold_eggs": closing.actual_sold_eggs,
            "actual_expenses": str(closing.actual_expenses) if closing.actual_expenses is not None else None,
            "has_manual_adjustments": bool(closing.has_manual_adjustments),
        }
        closing.actual_received_eggs = None
        closing.actual_sold_eggs = None
        closing.actual_expenses = None
        closing.has_manual_adjustments = False

        record_audit(
            db=db,
            user_id=current_user.id,
            action="day.manual_adjust_reset",
            table_name="daily_closings",
            record_id=str(target_date),
            old_value=old_value,
            new_value={"has_manual_adjustments": False},
        )
        db.commit()
        db.refresh(closing)

    book = calculate_daily_book(db, target_date)
    return _serialize_closing(db, target_date, closing, book)

