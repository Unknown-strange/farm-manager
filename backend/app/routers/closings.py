"""Daily closings router: reconciliation, end-of-day counts, and locking days."""

from datetime import date, datetime, timezone

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DailyClosing, User
from app.permissions import CLOSINGS_MANAGE
from app.schemas import CloseDayRequest, ClosingResponse, ManualDayAdjustmentsRequest
from app.security import require_permission
from app.services.audit import record_audit
from app.services.book import calculate_daily_book

router = APIRouter(prefix="/closings", tags=["closings"])


def _serialize_closing(target_date: date, closing: Optional[DailyClosing], book: Dict[str, Any]) -> ClosingResponse:
    computed_closing = book.get("computed_closing", book["closing"])
    counted = closing.counted_eggs if closing else None
    diff = (counted - computed_closing) if counted is not None else None

    return ClosingResponse(
        business_date=target_date,
        opening_override=closing.opening_override if closing else None,
        closing_eggs=computed_closing,
        counted_eggs=counted,
        difference_eggs=diff,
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


@router.get("/{target_date}", response_model=ClosingResponse)
def get_closing_info(
    target_date: date,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Returns computed closing stock and current reconciliation status for a date."""
    book = calculate_daily_book(db, target_date)
    closing = db.get(DailyClosing, target_date)
    return _serialize_closing(target_date, closing, book)


@router.post("/{target_date}", response_model=ClosingResponse)
def close_day(
    target_date: date,
    payload: CloseDayRequest,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Submits physical egg count, records reconciliation difference, and locks the business date."""
    book = calculate_daily_book(db, target_date)
    computed_closing = book.get("computed_closing", book["closing"])

    closing = db.get(DailyClosing, target_date)
    if not closing:
        closing = DailyClosing(business_date=target_date)
        db.add(closing)

    if payload.opening_override is not None:
        closing.opening_override = payload.opening_override

    if payload.actual_received_eggs is not None:
        closing.actual_received_eggs = payload.actual_received_eggs
    closing.closing_eggs = computed_closing
    closing.counted_eggs = payload.counted_eggs
    closing.actual_revenue = payload.actual_revenue
    closing.actual_expenses = payload.actual_expenses
    closing.actual_sold_eggs = payload.actual_sold_eggs
    closing.locked = True
    closing.closed_by = current_user.id
    closing.closed_at = datetime.now(timezone.utc)

    record_audit(
        db=db,
        user_id=current_user.id,
        action="day.close",
        table_name="daily_closings",
        record_id=str(target_date),
        new_value={
            "closing_eggs": computed_closing,
            "counted_eggs": payload.counted_eggs,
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
    return _serialize_closing(target_date, closing, refreshed_book)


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
    return _serialize_closing(target_date, closing, book)


@router.put("/{target_date}/adjustments", response_model=ClosingResponse)
def save_manual_day_adjustments(
    target_date: date,
    payload: ManualDayAdjustmentsRequest,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Saves manual per-day overrides for received eggs, sold eggs, and expenses without requiring a day lock."""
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
    return _serialize_closing(target_date, closing, book)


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
    return _serialize_closing(target_date, closing, book)

