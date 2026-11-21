"""Expenses router: recording expenses with undo windows and privacy protection."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import DailyClosing, DebtPayment, Expense, Setting, User
from app.permissions import (
    EXPENSES_CREATE,
    EXPENSES_EDIT,
    EXPENSES_READ,
    EXPENSES_UNDO_OWN,
    has_permission,
)
from app.schemas import (
    DebtPaymentResponse,
    ExpenseCreate,
    ExpenseCreateResponse,
    ExpenseResponse,
    ExpenseUpdate,
    PaymentRequest,
)
from app.security import (
    get_business_date,
    require_permission,
)
from app.services.audit import record_audit

router = APIRouter(prefix="/expenses", tags=["expenses"])


def _serialize_expense(db: Session, expense: Expense, creator_name: Optional[str] = None) -> ExpenseResponse:
    if creator_name is None:
        creator = db.get(User, expense.created_by)
        creator_name = creator.name if creator else None
    payment_rows = (
        db.execute(
            select(DebtPayment, User.name.label("creator_name"))
            .outerjoin(User, DebtPayment.created_by == User.id)
            .where(DebtPayment.expense_id == expense.id)
            .order_by(DebtPayment.created_at.desc(), DebtPayment.id.desc())
        ).all()
        if (expense.is_borrowed or expense.category == "borrowed" or not expense.paid)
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
    return ExpenseResponse(
        id=expense.id,
        category=expense.category,
        name=expense.name,
        quantity=expense.quantity,
        amount=expense.amount,
        is_borrowed=bool(expense.is_borrowed),
        paid=bool(expense.paid),
        amount_paid=expense.amount_paid,
        paid_by=expense.paid_by,
        paid_at=expense.paid_at,
        business_date=expense.business_date,
        created_by=expense.created_by,
        created_by_name=creator_name,
        voided=expense.voided,
        voided_by=expense.voided_by,
        voided_at=expense.voided_at,
        created_at=expense.created_at,
        payments=payments,
    )


def check_day_not_locked(db: Session, target_date: date) -> None:
    closing = db.get(DailyClosing, target_date)
    if closing and closing.locked:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"Day {target_date} is locked", "code": "DAY_LOCKED"},
        )


@router.post("", response_model=ExpenseCreateResponse, status_code=status.HTTP_201_CREATED)
def create_expense(
    payload: ExpenseCreate,
    current_user: User = Depends(require_permission(EXPENSES_CREATE)),
    db: Session = Depends(get_db),
):
    """Creates a new expense. Returns minimal payload with undo window to protect financial privacy."""
    today = get_business_date()
    granted = settings.role_permissions.get(current_user.role, set())
    can_edit_expenses = has_permission(granted, EXPENSES_EDIT)
    target_date = payload.business_date if (payload.business_date and can_edit_expenses) else today
    check_day_not_locked(db, target_date)

    now_utc = datetime.now(timezone.utc)
    undo_until = now_utc + timedelta(minutes=settings.STAFF_EXPENSE_UNDO_MINUTES)

    is_borrowed_flag = bool(payload.is_borrowed or payload.category == "borrowed")
    default_name = "Crates" if payload.category == "crates" else "Feed"

    expense = Expense(
        category=payload.category,
        name=payload.name if payload.name else default_name,
        quantity=payload.quantity,
        amount=payload.amount,
        is_borrowed=is_borrowed_flag,
        paid=not is_borrowed_flag,
        amount_paid=Decimal("0.00") if is_borrowed_flag else Decimal(str(payload.amount)),
        business_date=target_date,
        created_by=current_user.id,
        created_at=now_utc,
    )
    db.add(expense)
    db.flush()

    record_audit(
        db=db,
        user_id=current_user.id,
        action="expense.create",
        table_name="expenses",
        record_id=str(expense.id),
        new_value={
            "category": expense.category,
            "name": expense.name,
            "amount": str(expense.amount),
            "is_borrowed": expense.is_borrowed,
            "paid": expense.paid,
            "business_date": str(expense.business_date),
        },
    )
    db.commit()

    return ExpenseCreateResponse(
        id=expense.id,
        created_at=expense.created_at,
        undo_until=undo_until,
    )


@router.post("/{expense_id}/undo", status_code=status.HTTP_200_OK)
def undo_expense(
    expense_id: int,
    current_user: User = Depends(require_permission(EXPENSES_UNDO_OWN)),
    db: Session = Depends(get_db),
):
    """Allows staff to undo their own expense within the allowed time window."""
    expense = db.get(Expense, expense_id)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    if expense.created_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    check_day_not_locked(db, expense.business_date)

    now_utc = datetime.now(timezone.utc)
    created_at_utc = (
        expense.created_at
        if expense.created_at.tzinfo is not None
        else expense.created_at.replace(tzinfo=timezone.utc)
    )
    max_undo_time = created_at_utc + timedelta(minutes=settings.STAFF_EXPENSE_UNDO_MINUTES)
    if now_utc > max_undo_time:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": "Expense undo window has expired", "code": "UNDO_EXPIRED"},
        )

    expense.voided = True
    expense.voided_by = current_user.id
    expense.voided_at = now_utc

    record_audit(
        db=db,
        user_id=current_user.id,
        action="expense.undo",
        table_name="expenses",
        record_id=str(expense.id),
        old_value={"voided": False},
        new_value={"voided": True, "voided_by": current_user.id},
    )
    db.commit()
    return {"detail": "Expense successfully undone"}


@router.get("", response_model=List[ExpenseResponse])
def list_expenses(
    target_date: Optional[date] = Query(None, alias="date"),
    category: Optional[str] = None,
    user_id: Optional[int] = None,
    current_user: User = Depends(require_permission(EXPENSES_READ)),
    db: Session = Depends(get_db),
):
    """Lists expenses. Forbidden for staff users who lack expenses:read permission."""
    query = select(Expense, User.name.label("creator_name")).join(User, Expense.created_by == User.id)

    if target_date:
        query = query.where(Expense.business_date == target_date)
    if category:
        query = query.where(Expense.category == category)
    if user_id:
        query = query.where(Expense.created_by == user_id)

    query = query.order_by(Expense.created_at.desc(), Expense.id.desc())
    rows = db.execute(query).all()

    return [_serialize_expense(db, r.Expense, creator_name=r.creator_name) for r in rows]


@router.patch("/{expense_id}", response_model=ExpenseResponse)
def update_expense(
    expense_id: int,
    payload: ExpenseUpdate,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Updates an expense record (admin only)."""
    expense = db.get(Expense, expense_id)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    check_day_not_locked(db, expense.business_date)

    old_val = {
        "category": expense.category,
        "name": expense.name,
        "quantity": expense.quantity,
        "amount": str(expense.amount),
        "is_borrowed": expense.is_borrowed,
        "paid": expense.paid,
        "amount_paid": str(expense.amount_paid) if expense.amount_paid is not None else None,
    }

    if payload.category is not None:
        expense.category = payload.category
        if payload.category == "borrowed" and payload.is_borrowed is None:
            expense.is_borrowed = True
            expense.paid = False
            if expense.amount_paid is None:
                expense.amount_paid = Decimal("0.00")
    if payload.name is not None:
        expense.name = payload.name
    if payload.quantity is not None:
        expense.quantity = payload.quantity
    if payload.amount is not None:
        expense.amount = payload.amount
        if not expense.is_borrowed and expense.paid:
            expense.amount_paid = payload.amount
        elif expense.amount_paid is not None:
            expense.paid = Decimal(str(expense.amount_paid)) >= Decimal(str(payload.amount))
    if payload.is_borrowed is not None:
        expense.is_borrowed = payload.is_borrowed
        if payload.is_borrowed and expense.paid_at is None:
            expense.paid = False
            expense.amount_paid = Decimal("0.00")
        elif not payload.is_borrowed:
            expense.paid = True
            expense.amount_paid = expense.amount

    record_audit(
        db=db,
        user_id=current_user.id,
        action="expense.edit",
        table_name="expenses",
        record_id=str(expense.id),
        old_value=old_val,
        new_value={
            "category": expense.category,
            "name": expense.name,
            "quantity": expense.quantity,
            "amount": str(expense.amount),
            "is_borrowed": expense.is_borrowed,
            "paid": expense.paid,
            "amount_paid": str(expense.amount_paid) if expense.amount_paid is not None else None,
        },
    )
    db.commit()
    db.refresh(expense)

    return _serialize_expense(db, expense)


@router.post("/{expense_id}/pay", response_model=ExpenseResponse)
def mark_expense_paid(
    expense_id: int,
    payload: Optional[PaymentRequest] = Body(default=None),
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Marks a borrowed expense as paid in full or in bits (partial payment), deducting it from Money We Have."""
    expense = db.get(Expense, expense_id)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    total_amount = Decimal(str(expense.amount or 0))
    if expense.amount_paid is not None:
        current_paid = min(total_amount, max(Decimal("0.00"), Decimal(str(expense.amount_paid))))
    else:
        current_paid = total_amount if expense.paid else Decimal("0.00")

    remaining = max(Decimal("0.00"), total_amount - current_paid)
    now_utc = datetime.now(timezone.utc)
    pay_date = (payload.payment_date if (payload and payload.payment_date) else get_business_date())

    old_val = {
        "paid": expense.paid,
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
            pay_delta = min(total_amount, req_amt)
            new_paid = total_amount
    else:
        # Full remaining payment (default when no body or no amount is sent)
        pay_delta = remaining if remaining > Decimal("0.00") else total_amount
        new_paid = total_amount

    if payload and payload.reapply_to_money:
        setting = db.get(Setting, 1)
        if setting:
            # If the expense was already marked paid previously before target_present_money was set,
            # or user explicitly wants to force-deduct the already-paid portion from Money We Have:
            reapply_amt = (
                round(Decimal(str(payload.amount)), 2)
                if payload.amount is not None
                else (current_paid if (current_paid > Decimal("0.00") and new_paid == current_paid) else Decimal("0.00"))
            )
            if reapply_amt > Decimal("0.00"):
                setting.beginning_money = round(Decimal(str(setting.beginning_money or 0)) - reapply_amt, 2)

    expense.is_borrowed = True
    expense.amount_paid = new_paid
    expense.paid = bool(new_paid >= total_amount)
    if new_paid > Decimal("0.00"):
        expense.paid_by = current_user.id
        expense.paid_at = now_utc
    else:
        expense.paid_by = None
        expense.paid_at = None

    if pay_delta != Decimal("0.00") or (payload and payload.reapply_to_money):
        logged_amt = pay_delta if pay_delta != Decimal("0.00") else (payload.amount or new_paid)
        db.add(
            DebtPayment(
                expense_id=expense.id,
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
        action="expense.pay",
        table_name="expenses",
        record_id=str(expense.id),
        old_value=old_val,
        new_value={
            "paid": expense.paid,
            "amount_paid": str(expense.amount_paid),
            "paid_by": current_user.id,
            "paid_at": str(now_utc),
        },
    )
    db.commit()
    db.refresh(expense)

    return _serialize_expense(db, expense)


@router.post("/{expense_id}/unpay", response_model=ExpenseResponse)
def mark_expense_unpaid(
    expense_id: int,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Reverts a paid borrowed expense back to unpaid (Admin only), restoring Money We Have."""
    expense = db.get(Expense, expense_id)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    old_val = {
        "paid": expense.paid,
        "amount_paid": str(expense.amount_paid) if expense.amount_paid is not None else None,
    }
    expense.is_borrowed = True
    expense.paid = False
    expense.amount_paid = Decimal("0.00")
    expense.paid_by = None
    expense.paid_at = None

    for p in list(expense.payments):
        db.delete(p)

    record_audit(
        db=db,
        user_id=current_user.id,
        action="expense.unpay",
        table_name="expenses",
        record_id=str(expense.id),
        old_value=old_val,
        new_value={"paid": False, "amount_paid": "0.00", "paid_by": None, "paid_at": None},
    )
    db.commit()
    db.refresh(expense)

    return _serialize_expense(db, expense)


@router.post("/{expense_id}/void", response_model=ExpenseResponse)
@router.delete("/{expense_id}", response_model=ExpenseResponse)
def void_expense(
    expense_id: int,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Soft-voids (soft-deletes) an expense (admin only). Records are never hard-deleted."""
    expense = db.get(Expense, expense_id)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )

    check_day_not_locked(db, expense.business_date)

    expense.voided = True
    expense.voided_by = current_user.id
    expense.voided_at = datetime.now(timezone.utc)

    record_audit(
        db=db,
        user_id=current_user.id,
        action="expense.void",
        table_name="expenses",
        record_id=str(expense.id),
        old_value={"voided": False},
        new_value={"voided": True, "voided_by": current_user.id},
    )
    db.commit()
    db.refresh(expense)

    return _serialize_expense(db, expense)

