"""Cash book: every movement of physical cash and e-cash, and the balances they produce.

All money balances in the app come from `_flows`, so no two screens can disagree."""

from bisect import bisect_right
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import Date, Numeric, String, and_, case, cast, func, literal, or_, select, union_all
from sqlalchemy.orm import Session

from app.models import CashMovement, DailyClosing, DebtPayment, EggEvent, Expense, Setting, User

PHYSICAL = "physical"
ECASH = "ecash"
METHOD_NAMES = {PHYSICAL: "Physical", ECASH: "E-cash"}

ZERO = Decimal("0.00")


def _dec(value: Any) -> Decimal:
    return Decimal(str(value or 0))


def _event_paid_amount_expr():
    """Effective paid cash amount for a sold EggEvent (NULL-safe for legacy rows and partial payments)."""
    return case(
        (EggEvent.type != "sold", Decimal("0.00")),
        (EggEvent.amount_paid.isnot(None), EggEvent.amount_paid),
        (EggEvent.paid.is_(True), func.coalesce(EggEvent.amount, 0)),
        else_=Decimal("0.00"),
    )


def _event_unpaid_amount_expr():
    """Remaining unpaid balance for a borrowed sold EggEvent."""
    return case(
        (
            and_(EggEvent.type == "sold", EggEvent.is_borrowed.is_(True), EggEvent.paid.is_(False)),
            func.coalesce(EggEvent.amount, 0) - func.coalesce(EggEvent.amount_paid, 0),
        ),
        else_=Decimal("0.00"),
    )


def _expense_paid_amount_expr():
    """Effective paid cash amount for an Expense (NULL-safe for legacy rows and partial payments)."""
    return case(
        (Expense.amount_paid.isnot(None), Expense.amount_paid),
        (Expense.paid.is_(True), Expense.amount),
        else_=Decimal("0.00"),
    )


def _expense_unpaid_amount_expr():
    """Remaining unpaid balance for a borrowed Expense."""
    return case(
        (
            Expense.paid.is_(False),
            Expense.amount - func.coalesce(Expense.amount_paid, 0),
        ),
        else_=Decimal("0.00"),
    )


def get_beginning_money(db: Session) -> Decimal:
    """Returns the manual/beginning cash balance stored in settings."""
    setting = db.get(Setting, 1)
    return Decimal(str(setting.beginning_money)) if setting and setting.beginning_money is not None else Decimal("0.00")


# --- Per-day overrides entered before the cash book existed ---

def _between(column, start_date: Optional[date], end_date: Optional[date]) -> list:
    conditions = []
    if start_date is not None:
        conditions.append(column >= start_date)
    if end_date is not None:
        conditions.append(column <= end_date)
    return conditions


def _override_days(
    db: Session, start_date: Optional[date] = None, end_date: Optional[date] = None
) -> List[DailyClosing]:
    """Locked or manually adjusted days carrying at least one override."""
    return list(
        db.scalars(
            select(DailyClosing)
            .where(
                or_(DailyClosing.locked.is_(True), DailyClosing.has_manual_adjustments.is_(True)),
                or_(
                    DailyClosing.actual_revenue.isnot(None),
                    DailyClosing.actual_expenses.isnot(None),
                    DailyClosing.actual_sold_eggs.isnot(None),
                    DailyClosing.actual_received_eggs.isnot(None),
                ),
                *_between(DailyClosing.business_date, start_date, end_date),
            )
            .order_by(DailyClosing.business_date)
        ).all()
    )


def money_overrides_by_day(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[date, Tuple[Decimal, Decimal]]:
    """Returns {day: (revenue_adj, expense_adj)}, each being actual - recorded, for overridden days."""
    closings = [
        c
        for c in _override_days(db, start_date, end_date)
        if c.actual_expenses is not None or (c.locked and c.actual_revenue is not None)
    ]
    if not closings:
        return {}

    revenue = {
        r.day: (_dec(r.direct), _dec(r.all_paid))
        for r in db.execute(
            select(
                EggEvent.business_date.label("day"),
                func.sum(case((EggEvent.is_borrowed.is_(False), _event_paid_amount_expr()), else_=0)).label("direct"),
                func.sum(_event_paid_amount_expr()).label("all_paid"),
            )
            .where(EggEvent.voided.is_(False), *_between(EggEvent.business_date, start_date, end_date))
            .group_by(EggEvent.business_date)
        )
    }
    expenses = {
        r.day: (_dec(r.direct), _dec(r.incurred))
        for r in db.execute(
            select(
                Expense.business_date.label("day"),
                func.sum(case((Expense.is_borrowed.is_(False), _expense_paid_amount_expr()), else_=0)).label("direct"),
                func.sum(Expense.amount).label("incurred"),
            )
            .where(Expense.voided.is_(False), *_between(Expense.business_date, start_date, end_date))
            .group_by(Expense.business_date)
        )
    }

    result: Dict[date, Tuple[Decimal, Decimal]] = {}
    for c in closings:
        revenue_adj = expense_adj = ZERO
        if c.locked and c.actual_revenue is not None:
            actual = _dec(c.actual_revenue)
            direct, all_paid = revenue.get(c.business_date, (ZERO, ZERO))
            # An actual equal to a recorded figure was only auto-filled, so it is not an override
            if actual not in (direct, all_paid):
                revenue_adj = actual - direct
        if c.actual_expenses is not None:
            actual = _dec(c.actual_expenses)
            direct, incurred = expenses.get(c.business_date, (ZERO, ZERO))
            if c.has_manual_adjustments or actual not in (direct, incurred):
                expense_adj = actual - direct
        if revenue_adj or expense_adj:
            result[c.business_date] = (revenue_adj, expense_adj)
    return result


# --- Movements ---

def _debt_flows(model, payment_fk, paid_expr, sign: int, kind: str):
    """Selects for one side (sales or expenses): money settled on the spot, and each debt payment.

    `amount_paid` stays the authority on what was settled. Payments count on the day they were
    made; whatever they do not explain is one line on the paid date (or the original date)."""
    logged = (
        select(payment_fk.label("item_id"), func.sum(DebtPayment.amount).label("total"))
        .where(payment_fk.isnot(None))
        .group_by(payment_fk)
        .subquery()
    )
    unexplained = paid_expr - func.coalesce(logged.c.total, 0)
    note = EggEvent.note if model is EggEvent else Expense.name
    author = EggEvent.user_id if model is EggEvent else Expense.created_by
    settled = (
        select(
            case(
                (model.is_borrowed.is_(True), func.coalesce(func.date(model.paid_at, type_=Date), model.business_date)),
                else_=model.business_date,
            ).label("day"),
            model.created_at.label("at"),
            case((model.is_borrowed.is_(True), literal(f"{kind}_payment")), else_=literal(kind)).label("kind"),
            model.id.label("ref_id"),
            note.label("details"),
            model.payment_method.label("method"),
            cast(unexplained * sign, Numeric(12, 2)).label("amount"),
            author.label("user_id"),
        )
        .outerjoin(logged, logged.c.item_id == model.id)
        .where(model.voided.is_(False), unexplained != 0)
    )
    payments = (
        select(
            DebtPayment.payment_date,
            DebtPayment.created_at,
            literal(f"{kind}_payment"),
            model.id,
            note,
            DebtPayment.payment_method,
            cast(DebtPayment.amount * sign, Numeric(12, 2)),
            DebtPayment.created_by,
        )
        .join(model, payment_fk == model.id)
        .where(model.voided.is_(False))
    )
    return [settled, payments]


def _flows():
    """Every signed movement of money except the starting balance and day overrides."""
    lent = select(
        EggEvent.business_date,
        EggEvent.created_at,
        literal("money_lent"),
        EggEvent.id,
        EggEvent.note,
        EggEvent.payment_method,
        cast(-EggEvent.amount, Numeric(12, 2)),
        EggEvent.user_id,
    ).where(
        EggEvent.type == "sold",
        EggEvent.voided.is_(False),
        EggEvent.is_borrowed.is_(True),
        EggEvent.eggs == 0,
        EggEvent.amount.isnot(None),
    )

    def movement(method_column, sign: int):
        return select(
            CashMovement.business_date,
            CashMovement.created_at,
            cast(CashMovement.kind, String),
            CashMovement.id,
            CashMovement.note,
            method_column,
            cast(CashMovement.amount * sign, Numeric(12, 2)),
            CashMovement.created_by,
        ).where(CashMovement.voided.is_(False), method_column.isnot(None))

    return union_all(
        *_debt_flows(EggEvent, DebtPayment.event_id, _event_paid_amount_expr(), 1, "sale"),
        *_debt_flows(Expense, DebtPayment.expense_id, _expense_paid_amount_expr(), -1, "expense"),
        lent,
        movement(CashMovement.from_method, -1),
        movement(CashMovement.to_method, 1),
    ).subquery("flows")


class CashBalances:
    """Physical and e-cash balances at the end of any day, from a fixed number of queries."""

    def __init__(self, db: Session):
        flows = _flows()
        by_day: Dict[date, List[Decimal]] = {}
        for r in db.execute(
            select(flows.c.day, flows.c.method, func.sum(flows.c.amount).label("amount")).group_by(
                flows.c.day, flows.c.method
            )
        ):
            by_day.setdefault(r.day, [ZERO, ZERO])[r.method == ECASH] += _dec(r.amount)
        for day, (revenue_adj, expense_adj) in money_overrides_by_day(db).items():
            by_day.setdefault(day, [ZERO, ZERO])[0] += revenue_adj - expense_adj

        self.beginning = (get_beginning_money(db), ZERO)
        self._days = sorted(by_day)
        self._totals: List[Tuple[Decimal, Decimal]] = []
        physical, ecash = self.beginning
        for day in self._days:
            physical += by_day[day][0]
            ecash += by_day[day][1]
            self._totals.append((physical, ecash))

    def at(self, day: Optional[date] = None) -> Tuple[Decimal, Decimal]:
        """(physical, ecash) at the end of `day`; every recorded movement when omitted."""
        i = len(self._days) if day is None else bisect_right(self._days, day)
        return self._totals[i - 1] if i else self.beginning

    def total(self, day: Optional[date] = None) -> Decimal:
        return sum(self.at(day), ZERO)


def cash_book_lines(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    method: Optional[str] = None,
) -> Tuple[Decimal, List[Dict[str, Any]]]:
    """Returns (opening balance, movements oldest first with a running balance)."""
    balances = CashBalances(db)
    # Without a start date the book opens on the starting balance
    opening_pair = balances.at(date.fromordinal(start_date.toordinal() - 1)) if start_date else balances.beginning
    opening = sum(opening_pair, ZERO) if method is None else opening_pair[method == ECASH]

    flows = _flows()
    conditions = _between(flows.c.day, start_date, end_date)
    if method:
        conditions.append(flows.c.method == method)
    lines = [
        {
            "date": r.day,
            "kind": r.kind,
            "ref_id": r.ref_id,
            "details": r.details,
            "method": r.method,
            "amount": _dec(r.amount),
            "user_name": r.user_name,
            "_at": r.at.replace(tzinfo=None),
        }
        for r in db.execute(
            select(flows, User.name.label("user_name"))
            .outerjoin(User, User.id == flows.c.user_id)
            .where(*conditions)
        )
    ]
    if method != ECASH:
        for day, (revenue_adj, expense_adj) in money_overrides_by_day(db, start_date, end_date).items():
            for amount, details in ((revenue_adj, "Sales total corrected"), (-expense_adj, "Expense total corrected")):
                if amount:
                    lines.append(
                        {
                            "date": day,
                            "kind": "day_correction",
                            "ref_id": None,
                            "details": details,
                            "method": PHYSICAL,
                            "amount": amount,
                            "user_name": None,
                            "_at": None,
                        }
                    )
    # Day corrections go last within their day
    lines.sort(key=lambda x: (x["date"], x["_at"] is None, x["_at"] or 0, x["ref_id"] or 0, x["amount"]))
    running = opening
    for line in lines:
        del line["_at"]
        running += line["amount"]
        line["balance"] = running
    return opening, lines


def add_count_corrections(
    db: Session,
    day: date,
    differences: Tuple[Decimal, Decimal],
    user_id: int,
    note: str,
    closing_date: Optional[date] = None,
) -> None:
    """Adds one correction for each of (physical, ecash) that was over or short."""
    for method, difference in zip((PHYSICAL, ECASH), differences):
        if difference:
            db.add(
                CashMovement(
                    kind="correction",
                    from_method=method if difference < 0 else None,
                    to_method=method if difference > 0 else None,
                    amount=abs(difference),
                    note=note,
                    business_date=day,
                    closing_date=closing_date,
                    created_by=user_id,
                )
            )
    db.flush()
