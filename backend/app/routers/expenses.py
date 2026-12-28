"""Expenses router: recording expenses with undo windows and privacy protection."""

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import List, Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import settings
from app.database import get_db
from app.models import DebtPayment, Expense, ExpenseCategory, User
from app.permissions import (
    EXPENSES_CREATE,
    EXPENSES_EDIT,
    EXPENSES_READ,
    EXPENSES_UNDO_OWN,
    has_permission,
)
from app.schemas import (
    ExpenseCategoryCreate,
    ExpenseCategoryResponse,
    ExpenseCategoryUpdate,
    ExpenseCreate,
    ExpenseCreateResponse,
    ExpensePage,
    ExpenseResponse,
    ExpenseUpdate,
    PaymentRequest,
)
from app.security import (
    entry_date,
    get_user_permissions,
    require_permission,
)
from app.services.audit import record_audit
from app.services.book import _expense_category_expr, expense_totals_by_category
from app.services.cashbook import METHOD_NAMES, ZERO, _between
from app.services.csv_export import csv_response
from app.services.feed import assert_feed_not_negative, lock_feed
from app.services.payments import (
    check_day_not_locked,
    check_payments_not_locked,
    pay_debt,
    payment_responses,
    unpay_debt,
)

router = APIRouter(prefix="/expenses", tags=["expenses"])
categories_router = APIRouter(prefix="/expense-categories", tags=["expenses"])


def category_names(db: Session) -> dict:
    return {c.slug: c.name for c in db.scalars(select(ExpenseCategory))}


def serialize_expense(expense: Expense) -> ExpenseResponse:
    return ExpenseResponse(
        id=expense.id,
        category=expense.category,
        name=expense.name,
        quantity=expense.quantity,
        amount=expense.amount,
        is_borrowed=bool(expense.is_borrowed),
        paid=bool(expense.paid),
        amount_paid=expense.amount_paid,
        payment_method=expense.payment_method,
        feed_kg=expense.feed_kg,
        paid_by=expense.paid_by,
        paid_at=expense.paid_at,
        business_date=expense.business_date,
        created_by=expense.created_by,
        created_by_name=expense.creator.name,
        voided=expense.voided,
        voided_by=expense.voided_by,
        voided_at=expense.voided_at,
        created_at=expense.created_at,
        payments=payment_responses(expense),
    )


def _check_category(db: Session, slug: str) -> None:
    category = db.get(ExpenseCategory, slug)
    if not category or not category.is_active:
        raise HTTPException(status_code=400, detail="Choose an expense category from the list")


@router.post("", response_model=ExpenseCreateResponse, status_code=status.HTTP_201_CREATED)
def create_expense(
    payload: ExpenseCreate,
    current_user: User = Depends(require_permission(EXPENSES_CREATE)),
    db: Session = Depends(get_db),
):
    """Creates a new expense. Returns minimal payload with undo window to protect financial privacy."""
    granted = get_user_permissions(current_user)
    can_edit_expenses = has_permission(granted, EXPENSES_EDIT)
    target_date = entry_date(current_user, payload.business_date)
    check_day_not_locked(db, target_date)
    _check_category(db, payload.category)
    if payload.category == "feed" and not can_edit_expenses:
        raise HTTPException(status_code=403, detail="Only an admin can record feed purchases")

    now_utc = datetime.now(timezone.utc)
    undo_until = now_utc + timedelta(minutes=settings.STAFF_EXPENSE_UNDO_MINUTES)

    is_borrowed_flag = bool(payload.is_borrowed or payload.category == "borrowed")

    expense = Expense(
        category=payload.category,
        name=payload.name,
        quantity=payload.quantity,
        amount=payload.amount,
        payment_method=payload.payment_method,
        feed_kg=payload.feed_kg,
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
            "payment_method": expense.payment_method,
            "feed_kg": str(expense.feed_kg) if expense.feed_kg is not None else None,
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

    if expense.feed_kg is not None:
        lock_feed(db)
    expense.voided = True
    expense.voided_by = current_user.id
    expense.voided_at = now_utc
    db.flush()
    if expense.feed_kg is not None:
        assert_feed_not_negative(db)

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


def _expense_filters(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    category: Optional[str] = None,
    payment_status: Optional[Literal["paid", "unpaid"]] = Query(None, alias="status"),
    user_id: Optional[int] = None,
) -> list:
    """Query conditions shared by the expense table and its export."""
    conditions = [Expense.voided.is_(False), *_between(Expense.business_date, from_date, to_date)]
    if category:
        conditions.append(_expense_category_expr() == category)
    if payment_status:
        conditions.append(Expense.paid.is_(payment_status == "paid"))
    if user_id:
        conditions.append(Expense.created_by == user_id)
    return conditions


def _expense_query(conditions: list):
    return (
        select(Expense)
        .where(*conditions)
        .options(joinedload(Expense.creator), selectinload(Expense.payments).joinedload(DebtPayment.creator))
        .order_by(Expense.business_date.desc(), Expense.id.desc())
    )


@router.get("", response_model=ExpensePage)
def list_expenses(
    conditions: list = Depends(_expense_filters),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_permission(EXPENSES_READ)),
    db: Session = Depends(get_db),
):
    """One page of expenses, newest first, with totals for everything that matches the filter."""
    totals = expense_totals_by_category(db, *conditions)
    paid = sum((p for p, _ in totals.values()), ZERO)
    unpaid = sum((u for _, u in totals.values()), ZERO)
    return ExpensePage(
        items=[serialize_expense(e) for e in db.scalars(_expense_query(conditions).offset(offset).limit(limit))],
        count=db.scalar(select(func.count()).select_from(Expense).where(*conditions)),
        total=paid + unpaid,
        paid=paid,
        unpaid=unpaid,
        by_category={slug: p + u for slug, (p, u) in totals.items()},
    )


@router.get("/export")
def export_expenses(
    conditions: list = Depends(_expense_filters),
    current_user: User = Depends(require_permission(EXPENSES_READ)),
    db: Session = Depends(get_db),
):
    """Every expense that matches the filter, as CSV."""
    names = category_names(db)
    rows = [["Date", "Category", "What it was for", "Quantity", "Feed (kg)", "Paid with", "Amount", "Paid", "Not paid", "Recorded by"]]
    for e in (serialize_expense(x) for x in db.scalars(_expense_query(conditions))):
        # Part payments can mix physical and e-cash, so list what was actually used
        methods = {p.payment_method for p in e.payments} or ({e.payment_method} if e.amount_paid else set())
        rows.append([
            e.business_date,
            names.get(e.category, e.category),
            e.name,
            e.quantity or "",
            e.feed_kg if e.feed_kg is not None else "",
            " + ".join(METHOD_NAMES[m] for m in sorted(methods, reverse=True)),
            f"{e.amount:.2f}",
            f"{e.amount_paid:.2f}",
            f"{e.amount_remaining:.2f}",
            e.created_by_name,
        ])
    return csv_response(rows, "expenses.csv")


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

    if payload.payment_method is not None:
        expense.payment_method = payload.payment_method
    if payload.category is not None and payload.category != expense.category:
        if payload.category != "borrowed":
            _check_category(db, payload.category)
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

    old_kg = expense.feed_kg
    if expense.category != "feed":
        expense.feed_kg = None
    elif payload.feed_kg is not None:
        expense.feed_kg = payload.feed_kg
    if expense.feed_kg != old_kg:
        lock_feed(db)
        db.flush()
        assert_feed_not_negative(db)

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

    return serialize_expense(expense)


@router.post("/{expense_id}/pay", response_model=ExpenseResponse)
def mark_expense_paid(
    expense_id: int,
    payload: Optional[PaymentRequest] = Body(default=None),
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Records a full or part payment to a creditor."""
    expense = db.get(Expense, expense_id, with_for_update=True)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )
    pay_debt(db, expense, payload, current_user, "expense.pay")
    db.commit()
    db.refresh(expense)
    return serialize_expense(expense)


@router.post("/{expense_id}/unpay", response_model=ExpenseResponse)
def mark_expense_unpaid(
    expense_id: int,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Makes the whole amount of an expense owed again."""
    expense = db.get(Expense, expense_id, with_for_update=True)
    if not expense or expense.voided:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Expense not found", "code": "NOT_FOUND"},
        )
    unpay_debt(db, expense, current_user, "expense.unpay")
    db.commit()
    db.refresh(expense)
    return serialize_expense(expense)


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
    check_payments_not_locked(db, expense)

    if expense.feed_kg is not None:
        lock_feed(db)
    expense.voided = True
    expense.voided_by = current_user.id
    expense.voided_at = datetime.now(timezone.utc)
    db.flush()
    if expense.feed_kg is not None:
        assert_feed_not_negative(db)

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

    return serialize_expense(expense)


@categories_router.get("", response_model=List[ExpenseCategoryResponse])
def list_categories(
    current_user: User = Depends(require_permission(EXPENSES_CREATE, EXPENSES_READ)),
    db: Session = Depends(get_db),
):
    """All categories, including hidden ones, because old expenses still need their names."""
    return db.scalars(select(ExpenseCategory).order_by(func.lower(ExpenseCategory.name))).all()


@categories_router.post("", response_model=ExpenseCategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: ExpenseCategoryCreate,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Adds a category. Adding one that was hidden brings it back."""
    name = " ".join(payload.name.split())
    slug = re.sub(r"\W+", "-", name.lower()).strip("-")
    if not slug or slug == "borrowed":
        raise HTTPException(status_code=400, detail="Choose another name for this category")
    category = db.get(ExpenseCategory, slug)
    if category and category.is_active:
        raise HTTPException(status_code=409, detail=f"{category.name} is already in the list")
    if category:
        category.is_active = True
    else:
        category = ExpenseCategory(slug=slug, name=name, is_active=True)
        db.add(category)
    record_audit(db, current_user.id, "category.create", "expense_categories", slug, new_value={"name": category.name})
    db.commit()
    return category


@categories_router.patch("/{slug}", response_model=ExpenseCategoryResponse)
def update_category(
    slug: str,
    payload: ExpenseCategoryUpdate,
    current_user: User = Depends(require_permission(EXPENSES_EDIT)),
    db: Session = Depends(get_db),
):
    """Hides a category from new expenses, or brings it back. Old expenses keep it."""
    category = db.get(ExpenseCategory, slug)
    if not category:
        raise HTTPException(status_code=404, detail="Category not found")
    if slug == "feed" and not payload.is_active:
        raise HTTPException(status_code=400, detail="Feed is used by the Feed page and cannot be hidden")
    category.is_active = payload.is_active
    record_audit(db, current_user.id, "category.update", "expense_categories", slug, new_value={"is_active": payload.is_active})
    db.commit()
    return category
