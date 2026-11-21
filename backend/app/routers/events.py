"""Egg events router: recording sales, receipts, breakages, with scoping and idempotency."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import DailyClosing, DebtPayment, EggEvent, Setting, User
from app.permissions import (
    CLOSINGS_MANAGE,
    EVENTS_CREATE,
    EVENTS_EDIT_ALL,
    EVENTS_EDIT_OWN,
    EVENTS_READ_ALL,
    EVENTS_READ_OWN,
    EVENTS_VOID_ALL,
    EVENTS_VOID_OWN,
    has_permission,
)
from app.schemas import DebtPaymentResponse, EventCreate, EventResponse, EventUpdate, PaymentRequest
from app.security import (
    get_business_date,
    require_permission,
    scope_events,
)
from app.services.audit import record_audit
from app.services.book import assert_stock_non_negative

router = APIRouter(prefix="/events", tags=["events"])


def _serialize_event(db: Session, event: EggEvent, user_name: Optional[str] = None) -> EventResponse:
    if user_name is None:
        user = db.get(User, event.user_id)
        user_name = user.name if user else None
    payment_rows = (
        db.execute(
            select(DebtPayment, User.name.label("creator_name"))
            .outerjoin(User, DebtPayment.created_by == User.id)
            .where(DebtPayment.event_id == event.id)
            .order_by(DebtPayment.created_at.desc(), DebtPayment.id.desc())
        ).all()
        if event.is_borrowed
        else []
    )
    payments = [
        DebtPaymentResponse(
            id=p.DebtPayment.id,
            event_id=p.DebtPayment.event_id,
            expense_id=p.DebtPayment.expense_id,
            amount=p.DebtPayment.amount,
            payment_date=p.DebtPayment.payment_date,
            note=p.DebtPayment.note,
            created_by=p.DebtPayment.created_by,
            created_by_name=p.creator_name,
            created_at=p.DebtPayment.created_at,
        )
        for p in payment_rows
    ]
    return EventResponse(
        id=event.id,
        user_id=event.user_id,
        user_name=user_name,
        type=event.type,
        eggs=event.eggs,
        amount=event.amount,
        is_borrowed=event.is_borrowed,
        paid=event.paid,
        amount_paid=event.amount_paid,
        paid_by=event.paid_by,
        paid_at=event.paid_at,
        exclude_from_stock=event.exclude_from_stock,
        note=event.note,
        occurred_at=event.occurred_at,
        business_date=event.business_date,
        voided=event.voided,
        voided_by=event.voided_by,
        voided_at=event.voided_at,
        idempotency_key=event.idempotency_key,
        created_at=event.created_at,
        payments=payments,
    )


def check_day_not_locked(db: Session, target_date: date) -> None:
    """Raises 409 Conflict if target_date has already been locked by admin."""
    closing = db.get(DailyClosing, target_date)
    if closing and closing.locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"Day {target_date} is closed and locked for entries", "code": "DAY_LOCKED"},
        )


@router.post("", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def create_event(
    payload: EventCreate,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(require_permission(EVENTS_CREATE)),
    db: Session = Depends(get_db),
):
    """Records an egg event (sale, received, or cracked)."""
    # 1. Idempotency check
    if idempotency_key:
        stmt = select(EggEvent).where(EggEvent.idempotency_key == idempotency_key)
        existing = db.scalar(stmt)
        if existing:
            return existing

    today = get_business_date()
    granted = settings.role_permissions.get(current_user.role, set())
    can_edit_all = has_permission(granted, EVENTS_EDIT_ALL)

    target_date = payload.business_date if (payload.business_date and can_edit_all) else today
    check_day_not_locked(db, target_date)

    # 2. Resolve eggs and amount if crates/price_per_crate are provided
    setting = db.get(Setting, 1)
    per_crate = setting.eggs_per_crate if setting else 30

    total_eggs = payload.eggs
    if total_eggs is None and payload.crates is not None:
        total_eggs = payload.crates * per_crate
    if total_eggs is None:
        total_eggs = 0

    total_amount = payload.amount
    if payload.type == "sold":
        if payload.crates is not None and payload.price_per_crate is not None:
            total_amount = round(Decimal(payload.crates) * Decimal(payload.price_per_crate), 2)
        elif total_eggs > 0 and payload.price_per_egg is not None:
            total_amount = round(Decimal(total_eggs) * Decimal(payload.price_per_egg), 2)

    exclude_from_stock = True if total_eggs == 0 else (bool(payload.exclude_from_stock) if can_edit_all else False)

    # Stock feasibility check for egg deductions (unless historical debt entry or money-only loan excluded from current physical stock)
    if payload.type == "sold" and not exclude_from_stock and total_eggs > 0:
        assert_stock_non_negative(db, target_date, -total_eggs)

    is_borrowed = bool(payload.is_borrowed) if payload.type == "sold" else False
    paid = not is_borrowed
    initial_amount_paid: Optional[Decimal] = None
    if payload.type == "sold" and total_amount is not None:
        initial_amount_paid = Decimal("0.00") if is_borrowed else Decimal(str(total_amount))

    # 3. Create event
    event = EggEvent(
        user_id=current_user.id,
        type=payload.type,
        eggs=total_eggs,
        amount=total_amount,
        is_borrowed=is_borrowed,
        paid=paid,
        amount_paid=initial_amount_paid,
        exclude_from_stock=exclude_from_stock,
        note=payload.note,
        occurred_at=datetime.now(timezone.utc),
        business_date=target_date,
        idempotency_key=idempotency_key,
    )
    db.add(event)
    db.flush()

    record_audit(
        db=db,
        user_id=current_user.id,
        action="event.create",
        table_name="egg_events",
        record_id=str(event.id),
        new_value={
            "type": event.type,
            "eggs": event.eggs,
            "amount": str(event.amount) if event.amount else None,
            "is_borrowed": event.is_borrowed,
            "paid": event.paid,
            "amount_paid": str(event.amount_paid) if event.amount_paid is not None else None,
            "exclude_from_stock": event.exclude_from_stock,
            "business_date": str(event.business_date),
        },
    )
    db.commit()
    db.refresh(event)

    return _serialize_event(db, event, user_name=current_user.name)


@router.get("", response_model=List[EventResponse])
def list_events(
    target_date: Optional[date] = Query(None, alias="date"),
    user_id: Optional[int] = None,
    event_type: Optional[str] = Query(None, alias="type"),
    borrowed_only: Optional[bool] = Query(None, alias="borrowed"),
    paid_filter: Optional[bool] = Query(None, alias="paid"),
    current_user: User = Depends(require_permission(EVENTS_READ_OWN, EVENTS_READ_ALL)),
    db: Session = Depends(get_db),
):
    """Lists egg events, scoped automatically by ownership and optional filters."""
    query = select(EggEvent, User.name.label("user_name")).join(User, EggEvent.user_id == User.id)

    # Ownership scoping
    query = scope_events(query, current_user)

    if target_date:
        query = query.where(EggEvent.business_date == target_date)
    if user_id:
        query = query.where(EggEvent.user_id == user_id)
    if event_type:
        query = query.where(EggEvent.type == event_type)
    if borrowed_only is not None:
        query = query.where(EggEvent.is_borrowed.is_(borrowed_only))
    if paid_filter is not None:
        query = query.where(EggEvent.paid.is_(paid_filter))

    query = query.order_by(EggEvent.occurred_at.desc(), EggEvent.id.desc())
    rows = db.execute(query).all()

    return [_serialize_event(db, r.EggEvent, user_name=r.user_name) for r in rows]


@router.patch("/{event_id}", response_model=EventResponse)
def update_event(
    event_id: int,
    payload: EventUpdate,
    current_user: User = Depends(require_permission(EVENTS_EDIT_OWN, EVENTS_EDIT_ALL)),
    db: Session = Depends(get_db),
):
    """Updates an existing egg event respecting same-day and ownership constraints."""
    event = db.get(EggEvent, event_id)
    if not event or event.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Event not found", "code": "NOT_FOUND"},
        )

    check_day_not_locked(db, event.business_date)
    today = get_business_date()

    granted = settings.role_permissions.get(current_user.role, set())
    can_edit_all = has_permission(granted, EVENTS_EDIT_ALL)

    # Ownership and same-day rule for staff
    if not can_edit_all:
        if event.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"detail": "Event not found", "code": "NOT_FOUND"},
            )
        if event.business_date != today:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"detail": "Can only edit entries recorded today", "code": "SAME_DAY_ONLY"},
            )

    old_val = {
        "eggs": event.eggs,
        "amount": str(event.amount) if event.amount else None,
        "is_borrowed": event.is_borrowed,
        "paid": event.paid,
        "note": event.note,
    }

    setting = db.get(Setting, 1)
    per_crate = setting.eggs_per_crate if setting else 30

    new_eggs = payload.eggs
    if new_eggs is None and payload.crates is not None:
        new_eggs = payload.crates * per_crate

    new_amount = payload.amount
    if payload.crates is not None and payload.price_per_crate is not None and new_amount is None:
        new_amount = round(Decimal(payload.crates) * Decimal(payload.price_per_crate), 2)
    elif (new_eggs or event.eggs) is not None and payload.price_per_egg is not None and new_amount is None:
        eggs_for_calc = new_eggs if new_eggs is not None else event.eggs
        new_amount = round(Decimal(eggs_for_calc) * Decimal(payload.price_per_egg), 2)

    if new_eggs is not None:
        delta = new_eggs - event.eggs
        if event.type == "sold":
            assert_stock_non_negative(db, event.business_date, -delta)
        event.eggs = new_eggs

    if new_amount is not None:
        if event.type != "sold":
            raise HTTPException(status_code=400, detail="Only sold events can carry an amount")
        event.amount = new_amount
        if not event.is_borrowed and event.paid:
            event.amount_paid = new_amount
        elif event.amount_paid is not None:
            event.paid = Decimal(str(event.amount_paid)) >= Decimal(str(new_amount))

    if payload.is_borrowed is not None:
        if event.type != "sold":
            raise HTTPException(status_code=400, detail="Only sold events can be marked as borrowed")
        event.is_borrowed = payload.is_borrowed
        if not payload.is_borrowed:
            event.paid = True
            event.amount_paid = event.amount
        elif not event.paid and event.amount_paid is None:
            event.amount_paid = Decimal("0.00")

    if payload.note is not None:
        event.note = payload.note

    record_audit(
        db=db,
        user_id=current_user.id,
        action="event.edit",
        table_name="egg_events",
        record_id=str(event.id),
        old_value=old_val,
        new_value={
            "eggs": event.eggs,
            "amount": str(event.amount) if event.amount else None,
            "is_borrowed": event.is_borrowed,
            "paid": event.paid,
            "amount_paid": str(event.amount_paid) if event.amount_paid is not None else None,
            "note": event.note,
        },
    )
    db.commit()
    db.refresh(event)

    return _serialize_event(db, event)


@router.post("/{event_id}/pay", response_model=EventResponse)
def mark_borrowed_sale_paid(
    event_id: int,
    payload: Optional[PaymentRequest] = Body(default=None),
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Marks a borrowed (credit) sale as paid in full or in bits (partial payment). Restricted strictly to Admin."""
    event = db.get(EggEvent, event_id)
    if not event or event.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Event not found", "code": "NOT_FOUND"},
        )

    if event.type != "sold" or not event.is_borrowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": "Only borrowed sales can be marked as paid", "code": "BAD_REQUEST"},
        )

    total_amount = Decimal(str(event.amount or 0))
    if event.amount_paid is not None:
        current_paid = min(total_amount, max(Decimal("0.00"), Decimal(str(event.amount_paid))))
    else:
        current_paid = total_amount if event.paid else Decimal("0.00")

    remaining = max(Decimal("0.00"), total_amount - current_paid)
    now_utc = datetime.now(timezone.utc)
    pay_date = (payload.payment_date if (payload and payload.payment_date) else get_business_date())

    old_val = {
        "is_borrowed": event.is_borrowed,
        "paid": event.paid,
        "amount_paid": str(current_paid),
    }

    if payload and payload.set_paid_amount is not None:
        target_paid = min(total_amount, max(Decimal("0.00"), round(Decimal(str(payload.set_paid_amount)), 2)))
        pay_delta = target_paid - current_paid
        new_paid = target_paid
    elif payload and payload.amount is not None:
        req_amt = round(Decimal(str(payload.amount)), 2)
        if remaining > Decimal("0.00"):
            pay_delta = min(remaining, req_amt)
            new_paid = round(current_paid + pay_delta, 2)
        else:
            # Already marked as paid; if reapply_to_money is requested or adjusting
            pay_delta = min(total_amount, req_amt)
            new_paid = total_amount
    else:
        # Full remaining payment (default when no body or no amount is sent)
        pay_delta = remaining if remaining > Decimal("0.00") else total_amount
        new_paid = total_amount

    if payload and payload.reapply_to_money:
        setting = db.get(Setting, 1)
        if setting:
            # If the item was already marked paid previously (current_paid > 0 and remaining == 0)
            # or user explicitly wants to force-add the already-paid portion to beginning_money:
            reapply_amt = (
                round(Decimal(str(payload.amount)), 2)
                if payload.amount is not None
                else (current_paid if (current_paid > Decimal("0.00") and new_paid == current_paid) else Decimal("0.00"))
            )
            if reapply_amt > Decimal("0.00"):
                setting.beginning_money = round(Decimal(str(setting.beginning_money or 0)) + reapply_amt, 2)

    event.amount_paid = new_paid
    event.paid = bool(new_paid >= total_amount)
    if new_paid > Decimal("0.00"):
        event.paid_by = current_user.id
        event.paid_at = now_utc
    else:
        event.paid_by = None
        event.paid_at = None

    if pay_delta != Decimal("0.00") or (payload and payload.reapply_to_money):
        logged_amt = pay_delta if pay_delta != Decimal("0.00") else (payload.amount or new_paid)
        db.add(
            DebtPayment(
                event_id=event.id,
                amount=round(Decimal(str(logged_amt)), 2),
                payment_date=pay_date,
                note=payload.note if payload else None,
                created_by=current_user.id,
                created_at=now_utc,
            )
        )

    record_audit(
        db=db,
        user_id=current_user.id,
        action="event.mark_paid",
        table_name="egg_events",
        record_id=str(event.id),
        old_value=old_val,
        new_value={
            "is_borrowed": event.is_borrowed,
            "paid": event.paid,
            "amount_paid": str(event.amount_paid),
            "paid_by": current_user.id,
        },
    )
    db.commit()
    db.refresh(event)

    return _serialize_event(db, event)


@router.post("/{event_id}/unpay", response_model=EventResponse)
def mark_borrowed_sale_unpaid(
    event_id: int,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Reverts a borrowed (credit) sale back to unpaid status. Restricted strictly to Admin."""
    event = db.get(EggEvent, event_id)
    if not event or event.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Event not found", "code": "NOT_FOUND"},
        )

    if event.type != "sold" or not event.is_borrowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": "Only borrowed sales can have their paid status changed", "code": "BAD_REQUEST"},
        )

    old_val = {
        "is_borrowed": event.is_borrowed,
        "paid": event.paid,
        "amount_paid": str(event.amount_paid) if event.amount_paid is not None else None,
    }
    event.paid = False
    event.amount_paid = Decimal("0.00")
    event.paid_by = None
    event.paid_at = None

    for p in list(event.payments):
        db.delete(p)

    record_audit(
        db=db,
        user_id=current_user.id,
        action="event.mark_unpaid",
        table_name="egg_events",
        record_id=str(event.id),
        old_value=old_val,
        new_value={"is_borrowed": event.is_borrowed, "paid": False, "amount_paid": "0.00"},
    )
    db.commit()
    db.refresh(event)

    return _serialize_event(db, event)


@router.post("/{event_id}/void", response_model=EventResponse)
@router.delete("/{event_id}", response_model=EventResponse)
def void_event(
    event_id: int,
    current_user: User = Depends(require_permission(EVENTS_VOID_OWN, EVENTS_VOID_ALL)),
    db: Session = Depends(get_db),
):
    """Soft-voids (soft-deletes) an egg event with audit tracking. Records are never hard-deleted."""
    event = db.get(EggEvent, event_id)
    if not event or event.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Event not found", "code": "NOT_FOUND"},
        )

    check_day_not_locked(db, event.business_date)
    today = get_business_date()

    granted = settings.role_permissions.get(current_user.role, set())
    can_void_all = has_permission(granted, EVENTS_VOID_ALL)

    if not can_void_all:
        if event.user_id != current_user.id:
            raise HTTPException(status_code=404, detail={"detail": "Event not found", "code": "NOT_FOUND"})
        if event.business_date != today:
            raise HTTPException(
                status_code=403,
                detail={"detail": "Can only void entries recorded today", "code": "SAME_DAY_ONLY"},
            )

    event.voided = True
    event.voided_by = current_user.id
    event.voided_at = datetime.now(timezone.utc)

    record_audit(
        db=db,
        user_id=current_user.id,
        action="event.void",
        table_name="egg_events",
        record_id=str(event.id),
        old_value={"voided": False},
        new_value={"voided": True, "voided_by": current_user.id},
    )
    db.commit()
    db.refresh(event)

    return _serialize_event(db, event)

