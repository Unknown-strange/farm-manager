"""Rules shared by both kinds of debt: credit sales (debtors) and unpaid expenses (creditors)."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional, Union

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import DailyClosing, DebtPayment, EggEvent, Expense, User
from app.schemas import DebtPaymentResponse, PaymentRequest
from app.security import entry_date
from app.services.audit import record_audit

ZERO = Decimal("0.00")
DebtItem = Union[EggEvent, Expense]


def check_day_not_locked(db: Session, target_date: date) -> None:
    """Raises 409 Conflict if target_date has been closed."""
    closing = db.get(DailyClosing, target_date)
    if closing and closing.locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"Day {target_date} is closed and locked for entries", "code": "DAY_LOCKED"},
        )


def check_payments_not_locked(db: Session, item: DebtItem) -> None:
    """Removing payments would change the money already counted on a closed day."""
    for day in {p.payment_date for p in item.payments}:
        check_day_not_locked(db, day)


def payment_responses(item: DebtItem) -> List[DebtPaymentResponse]:
    return [
        DebtPaymentResponse(
            id=p.id,
            event_id=p.event_id,
            expense_id=p.expense_id,
            amount=p.amount,
            payment_method=p.payment_method,
            payment_date=p.payment_date,
            note=p.note,
            created_by=p.created_by,
            created_by_name=p.creator.name if p.creator else None,
            created_at=p.created_at,
        )
        for p in sorted(item.payments, key=lambda p: p.id, reverse=True)
    ]


def _state(item: DebtItem) -> dict:
    return {
        "is_borrowed": item.is_borrowed,
        "paid": item.paid,
        "amount_paid": str(item.amount_paid) if item.amount_paid is not None else None,
    }


def pay_debt(db: Session, item: DebtItem, payload: Optional[PaymentRequest], user: User, action: str) -> None:
    """Records a full or part payment, or corrects the amount paid so far. The caller loaded `item` for update."""
    payload = payload or PaymentRequest()
    total = Decimal(str(item.amount or 0))
    if item.amount_paid is not None:
        already_paid = min(total, max(ZERO, Decimal(str(item.amount_paid))))
    else:
        already_paid = total if item.paid else ZERO
    remaining = total - already_paid

    if payload.set_paid_amount is not None:
        delta = min(total, round(payload.set_paid_amount, 2)) - already_paid
    elif remaining <= 0:
        raise HTTPException(
            status_code=400, detail={"detail": "This is already paid in full", "code": "ALREADY_PAID"}
        )
    else:
        delta = remaining if payload.amount is None else min(remaining, round(payload.amount, 2))

    pay_date = entry_date(user, payload.payment_date)
    check_day_not_locked(db, pay_date)

    old_value = _state(item)
    now = datetime.now(timezone.utc)
    item.is_borrowed = True
    item.amount_paid = already_paid + delta
    item.paid = item.amount_paid >= total
    item.paid_by = user.id if item.amount_paid > 0 else None
    # Earlier money without a payment record is dated by paid_at, so later payments must not move it
    if item.amount_paid <= 0:
        item.paid_at = None
    elif already_paid <= 0:
        item.paid_at = now
    if delta:
        item.payments.append(
            DebtPayment(
                amount=delta,
                payment_method=payload.payment_method,
                payment_date=pay_date,
                note=payload.note,
                created_by=user.id,
                created_at=now,
            )
        )
    record_audit(
        db=db,
        user_id=user.id,
        action=action,
        table_name=item.__tablename__,
        record_id=str(item.id),
        old_value=old_value,
        new_value={**_state(item), "payment_method": payload.payment_method},
    )


def unpay_debt(db: Session, item: DebtItem, user: User, action: str) -> None:
    """Removes every payment, making the whole amount owed again."""
    check_payments_not_locked(db, item)
    old_value = _state(item)
    item.is_borrowed = True
    item.paid = False
    item.amount_paid = ZERO
    item.paid_by = None
    item.paid_at = None
    item.payments.clear()
    record_audit(
        db=db,
        user_id=user.id,
        action=action,
        table_name=item.__tablename__,
        record_id=str(item.id),
        old_value=old_value,
        new_value=_state(item),
    )
