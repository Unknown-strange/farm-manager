"""Debts router: debtors (credit sales, money lent) and creditors (unpaid expenses) on one page, no date needed."""

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database import get_db
from app.models import DebtPayment, EggEvent, Expense, User
from app.permissions import CLOSINGS_MANAGE
from app.routers.events import serialize_event
from app.routers.expenses import serialize_expense
from app.schemas import DebtsResponse
from app.security import require_permission

router = APIRouter(prefix="/debts", tags=["debts"])


@router.get("", response_model=DebtsResponse)
def list_debts(
    status: Literal["unpaid", "paid", "all"] = Query("unpaid"),
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Everything owed to the farm and by the farm, newest first."""

    def load(model, author, *conditions):
        if status != "all":
            conditions += (model.paid.is_(status == "paid"),)
        return db.scalars(
            select(model)
            .where(model.is_borrowed.is_(True), model.voided.is_(False), *conditions)
            .options(joinedload(author), selectinload(model.payments).joinedload(DebtPayment.creator))
            .order_by(model.business_date.desc(), model.id.desc())
        )

    debtors = [serialize_event(e) for e in load(EggEvent, EggEvent.user, EggEvent.type == "sold")]
    creditors = [serialize_expense(e) for e in load(Expense, Expense.creator)]
    return DebtsResponse(
        debtors=debtors,
        creditors=creditors,
        debtors_owed=sum((d.amount_remaining or 0 for d in debtors), Decimal(0)),
        creditors_owed=sum((c.amount_remaining or 0 for c in creditors), Decimal(0)),
    )
