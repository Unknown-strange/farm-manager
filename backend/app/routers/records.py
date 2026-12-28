"""Records router: eggs, sales, expenses and feed given in one list, newest first."""

from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Numeric, Text, and_, case, cast, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import EggEvent, Expense, FeedUsage, User
from app.permissions import EVENTS_READ_ALL, EVENTS_READ_OWN, EXPENSES_READ, has_permission
from app.schemas import RecordItem, RecordPage, RecordTotals
from app.security import get_user_permissions, require_permission
from app.services.book import _expense_category_expr, _expense_paid_amount_expr
from app.services.cashbook import _between

router = APIRouter(prefix="/records", tags=["records"])


def _visible_records(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    kind: Optional[Literal["received", "sold", "cracked", "expense", "feed"]] = None,
    user_id: Optional[int] = None,
    q: Optional[str] = Query(None, max_length=100),
    mine: bool = False,
    current_user: User = Depends(require_permission(EVENTS_READ_OWN, EVENTS_READ_ALL)),
):
    """The records this person may see that match the filters, as (table, conditions).

    People without the matching read permission only ever get their own records.
    """
    granted = get_user_permissions(current_user)
    own_events = mine or not has_permission(granted, EVENTS_READ_ALL)
    sees_costs = has_permission(granted, EXPENSES_READ)
    own_expenses = mine or not sees_costs

    events = select(
        EggEvent.type.label("kind"),
        EggEvent.id.label("id"),
        EggEvent.business_date.label("business_date"),
        EggEvent.created_at.label("created_at"),
        EggEvent.note.label("details"),
        EggEvent.eggs.label("eggs"),
        cast(null(), Numeric(12, 2)).label("kg"),
        EggEvent.amount.label("amount"),
        cast(null(), Text).label("category"),
        EggEvent.payment_method.label("payment_method"),
        EggEvent.is_borrowed.label("is_borrowed"),
        EggEvent.paid.label("paid"),
        case(
            (EggEvent.amount_paid.isnot(None), EggEvent.amount_paid),
            (EggEvent.paid.is_(True), EggEvent.amount),
            else_=0,
        ).label("amount_paid"),
        EggEvent.user_id.label("user_id"),
    ).where(EggEvent.voided.is_(False))
    expenses = select(
        literal("expense"),
        Expense.id,
        Expense.business_date,
        Expense.created_at,
        Expense.name,
        null(),
        Expense.feed_kg,
        Expense.amount,
        _expense_category_expr(),
        Expense.payment_method,
        Expense.is_borrowed,
        Expense.paid,
        _expense_paid_amount_expr(),
        Expense.created_by,
    ).where(Expense.voided.is_(False))
    feed = select(
        literal("feed"),
        FeedUsage.id,
        FeedUsage.business_date,
        FeedUsage.created_at,
        FeedUsage.note,
        null(),
        FeedUsage.kg,
        null(),
        null(),
        null(),
        literal(False),
        literal(True),
        null(),
        FeedUsage.created_by,
    ).where(FeedUsage.voided.is_(False))
    if own_events:
        events = events.where(EggEvent.user_id == current_user.id)
        feed = feed.where(FeedUsage.created_by == current_user.id)
    if own_expenses:
        expenses = expenses.where(Expense.created_by == current_user.id)
    if not sees_costs:
        # What feed cost is for the admin, also on purchases a worker recorded before that rule
        expenses = expenses.where(_expense_category_expr() != "feed")

    records = union_all(events, expenses, feed).subquery("records")
    conditions = _between(records.c.business_date, from_date, to_date)
    if kind:
        conditions.append(records.c.kind == kind)
    if user_id:
        conditions.append(records.c.user_id == user_id)
    if q and q.strip():
        conditions.append(records.c.details.icontains(q.strip(), autoescape=True))
    return records, conditions


@router.get("", response_model=RecordPage)
def list_records(
    visible: tuple = Depends(_visible_records),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """One page of records, newest first."""
    records, conditions = visible
    rows = db.execute(
        select(records, User.name.label("user_name"))
        .join(User, User.id == records.c.user_id)
        .where(*conditions)
        .order_by(records.c.business_date.desc(), records.c.created_at.desc(), records.c.kind, records.c.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return RecordPage(
        items=[RecordItem(**r) for r in rows.mappings()],
        count=db.scalar(select(func.count()).select_from(records).where(*conditions)),
    )


@router.get("/totals", response_model=RecordTotals)
def record_totals(visible: tuple = Depends(_visible_records), db: Session = Depends(get_db)):
    """Totals of the same records the list shows. Money lent out is not a sale."""
    records, conditions = visible
    r = records.c
    is_sale = and_(r.kind == "sold", r.eggs > 0)

    def total(value, condition):
        return func.coalesce(func.sum(case((condition, value))), 0)

    left = func.coalesce(r.amount, 0) - func.coalesce(r.amount_paid, 0)
    row = db.execute(
        select(
            func.count(case((is_sale, 1))).label("sales_count"),
            total(r.amount_paid, is_sale).label("sales_paid"),
            total(left, is_sale).label("sales_unpaid"),
            total(r.eggs, r.kind == "sold").label("eggs_sold"),
            total(r.eggs, r.kind == "received").label("eggs_added"),
            total(r.eggs, r.kind == "cracked").label("eggs_cracked"),
            total(r.amount_paid, r.kind == "expense").label("expenses_paid"),
            total(left, r.kind == "expense").label("expenses_unpaid"),
            total(r.kg, r.kind == "feed").label("feed_given_kg"),
        ).where(*conditions)
    ).one()
    return RecordTotals(**row._mapping)
