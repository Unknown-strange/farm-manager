"""Cash book router: physical cash and e-cash, every movement, transfers and counts."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CashMovement, User
from app.permissions import CLOSINGS_MANAGE
from app.schemas import (
    CashBalanceResponse,
    CashBookResponse,
    CashCountRequest,
    CashMovementCreate,
    PaymentMethod,
)
from app.security import entry_date, get_business_date, require_permission
from app.services.audit import record_audit
from app.services.cashbook import (
    ECASH,
    METHOD_NAMES,
    PHYSICAL,
    ZERO,
    CashBalances,
    add_count_corrections,
    cash_book_lines,
)
from app.services.csv_export import csv_response
from app.services.payments import check_day_not_locked

router = APIRouter(prefix="/cashbook", tags=["cashbook"])


def _balances(db: Session) -> CashBalanceResponse:
    physical, ecash = CashBalances(db).at()
    return CashBalanceResponse(physical=physical, ecash=ecash, total=physical + ecash)


@router.get("", response_model=CashBookResponse)
def get_cash_book(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    method: Optional[PaymentMethod] = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Current balances, plus one page of movements (newest first) with a running balance."""
    opening, lines = cash_book_lines(db, from_date, to_date, method)
    # A transfer is not income or spending unless one side is being looked at alone
    counted = [x["amount"] for x in lines if method or x["kind"] != "transfer"]
    newest_first = lines[::-1]
    return CashBookResponse(
        balances=_balances(db),
        opening=opening,
        money_in=sum((a for a in counted if a > 0), ZERO),
        money_out=-sum((a for a in counted if a < 0), ZERO),
        closing=lines[-1]["balance"] if lines else opening,
        lines=newest_first[offset : offset + limit],
        count=len(lines),
    )


@router.get("/balances", response_model=CashBalanceResponse)
def get_balances(
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    return _balances(db)


@router.get("/export")
def export_cash_book(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    method: Optional[PaymentMethod] = None,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    opening, lines = cash_book_lines(db, from_date, to_date, method)
    rows = [["Date", "Type", "Details", "Physical or E-cash", "Money in", "Money out", "Balance", "Recorded by"]]
    rows.append(["", "Opening balance", "", "", "", "", f"{opening:.2f}", ""])
    for x in lines:
        amount: Decimal = x["amount"]
        rows.append([
            x["date"],
            x["kind"].replace("_", " ").capitalize(),
            x["details"] or "",
            METHOD_NAMES[x["method"]],
            f"{amount:.2f}" if amount > 0 else "",
            f"{-amount:.2f}" if amount < 0 else "",
            f"{x['balance']:.2f}",
            x["user_name"] or "",
        ])
    return csv_response(rows, "cash_book.csv")


@router.post("/movements", response_model=CashBalanceResponse, status_code=201)
def add_movement(
    payload: CashMovementCreate,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Records owner money in or out, other income, or a transfer between physical cash and e-cash."""
    day = entry_date(current_user, payload.business_date)
    check_day_not_locked(db, day)
    other = ECASH if payload.method == PHYSICAL else PHYSICAL
    leaves = payload.kind in ("owner_out", "transfer")
    movement = CashMovement(
        kind=payload.kind,
        from_method=payload.method if leaves else None,
        to_method=other if payload.kind == "transfer" else None if leaves else payload.method,
        amount=payload.amount,
        note=payload.note,
        business_date=day,
        created_by=current_user.id,
    )
    db.add(movement)
    db.flush()
    record_audit(
        db,
        current_user.id,
        "cash.move",
        "cash_movements",
        str(movement.id),
        new_value={"kind": movement.kind, "method": payload.method, "amount": str(movement.amount), "date": str(day)},
    )
    db.commit()
    return _balances(db)


@router.post("/movements/{movement_id}/void", response_model=CashBalanceResponse)
def cancel_movement(
    movement_id: int,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    movement = db.get(CashMovement, movement_id)
    if not movement or movement.voided:
        raise HTTPException(status_code=404, detail="Cash book entry not found")
    check_day_not_locked(db, movement.business_date)
    movement.voided = True
    movement.voided_by = current_user.id
    movement.voided_at = datetime.now(timezone.utc)
    record_audit(
        db, current_user.id, "cash.void", "cash_movements", str(movement.id), {"voided": False}, {"voided": True}
    )
    db.commit()
    return _balances(db)


@router.post("/count", response_model=CashBalanceResponse)
def correct_balances(
    payload: CashCountRequest,
    current_user: User = Depends(require_permission(CLOSINGS_MANAGE)),
    db: Session = Depends(get_db),
):
    """Makes the book match the money actually held, leaving the difference as visible lines."""
    today = get_business_date()
    check_day_not_locked(db, today)
    physical, ecash = CashBalances(db).at()
    add_count_corrections(
        db, today, (payload.physical - physical, payload.ecash - ecash), current_user.id, "Balance corrected"
    )
    record_audit(
        db,
        current_user.id,
        "cash.count",
        "cash_movements",
        old_value={"physical": str(physical), "ecash": str(ecash)},
        new_value={"physical": str(payload.physical), "ecash": str(payload.ecash)},
    )
    db.commit()
    return _balances(db)
