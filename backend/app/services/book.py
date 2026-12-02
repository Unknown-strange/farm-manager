"""Daily book calculations and stock verification logic."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, case, func, not_, or_, select
from sqlalchemy.orm import Session

from app.models import DailyClosing, DebtPayment, EggEvent, Expense, Setting, User


def _event_paid_amount_expr():
    """Effective paid cash amount for a sold EggEvent (NULL-safe for legacy rows and partial payments)."""
    return case(
        (EggEvent.type != "sold", Decimal("0.00")),
        (EggEvent.amount_paid.isnot(None), EggEvent.amount_paid),
        (EggEvent.paid.is_(True), func.coalesce(EggEvent.amount, 0)),
        else_=Decimal("0.00"),
    )


def _event_net_cash_effect_expr():
    """Net effect of an EggEvent on Money We Have:
    - For egg sales (eggs > 0): +paid_amount
    - For money borrowed from us (eggs == 0, is_borrowed == True): (amount_paid - amount),
      meaning it reduces Money We Have by `amount` when borrowed, and increases Money We Have
      by each bit paid as it is repaid."""
    paid_expr = _event_paid_amount_expr()
    return case(
        (EggEvent.type != "sold", Decimal("0.00")),
        (
            and_(EggEvent.is_borrowed.is_(True), EggEvent.eggs == 0),
            paid_expr - func.coalesce(EggEvent.amount, 0),
        ),
        else_=paid_expr,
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


def get_first_opening_override(db: Session) -> int:
    """Returns beginning_eggs from settings."""
    setting = db.get(Setting, 1)
    return int(setting.beginning_eggs) if setting and setting.beginning_eggs else 0


def get_beginning_money(db: Session) -> Decimal:
    """Returns the manual/beginning cash balance stored in settings."""
    setting = db.get(Setting, 1)
    return Decimal(str(setting.beginning_money)) if setting and setting.beginning_money is not None else Decimal("0.00")


# --- Recorded (raw ledger) figures for a single date ---

def recorded_paid_revenue_on(db: Session, target_date: date) -> Decimal:
    """Sum of non-borrowed paid sale amounts recorded on target_date (excluding voided)."""
    val = db.scalar(
        select(
            func.coalesce(
                func.sum(_event_paid_amount_expr()),
                0,
            )
        ).where(
            EggEvent.business_date == target_date,
            EggEvent.voided.is_(False),
            EggEvent.is_borrowed.is_(False),
        )
    ) or 0
    return Decimal(str(val))


def recorded_expenses_on(db: Session, target_date: date) -> Decimal:
    """Sum of non-voided non-borrowed paid expense amounts recorded on target_date."""
    val = db.scalar(
        select(func.coalesce(func.sum(_expense_paid_amount_expr()), 0)).where(
            Expense.business_date == target_date,
            Expense.voided.is_(False),
            Expense.is_borrowed.is_(False),
        )
    ) or 0
    return Decimal(str(val))


def total_incurred_expenses_on(db: Session, target_date: date) -> Decimal:
    """Sum of all non-voided expenses (paid + borrowed) on target_date."""
    val = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.business_date == target_date,
            Expense.voided.is_(False),
        )
    ) or 0
    return Decimal(str(val))


def total_paid_revenue_with_borrowed_on(db: Session, target_date: date) -> Decimal:
    """Sum of all paid sale amounts (cash + paid borrowed) on target_date."""
    val = db.scalar(
        select(func.coalesce(func.sum(_event_paid_amount_expr()), 0)).where(
            EggEvent.business_date == target_date,
            EggEvent.voided.is_(False),
        )
    ) or 0
    return Decimal(str(val))


def recorded_received_eggs_on(db: Session, target_date: date) -> int:
    """Sum of received eggs recorded on target_date that affect physical stock."""
    val = db.scalar(
        select(func.coalesce(func.sum(EggEvent.eggs), 0)).where(
            EggEvent.business_date == target_date,
            EggEvent.type == "received",
            EggEvent.voided.is_(False),
            EggEvent.exclude_from_stock.is_(False),
        )
    ) or 0
    return int(val)


def recorded_sold_eggs_on(db: Session, target_date: date) -> int:
    """Sum of sold eggs recorded on target_date that affect physical stock."""
    val = db.scalar(
        select(func.coalesce(func.sum(EggEvent.eggs), 0)).where(
            EggEvent.business_date == target_date,
            EggEvent.type == "sold",
            EggEvent.voided.is_(False),
            EggEvent.exclude_from_stock.is_(False),
        )
    ) or 0
    return int(val)


def get_reconciliation_adjustments(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[Decimal, Decimal, int]:
    """Returns (revenue_adj, expense_adj, sold_eggs_adj) = sum of (actual - recorded) across
    locked or manually-adjusted days, optionally restricted to [start_date, end_date]."""
    stmt = select(DailyClosing).where(
        or_(DailyClosing.locked.is_(True), DailyClosing.has_manual_adjustments.is_(True)),
        or_(
            DailyClosing.actual_revenue.isnot(None),
            DailyClosing.actual_expenses.isnot(None),
            DailyClosing.actual_sold_eggs.isnot(None),
            DailyClosing.actual_received_eggs.isnot(None),
        ),
    )
    if start_date is not None:
        stmt = stmt.where(DailyClosing.business_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(DailyClosing.business_date <= end_date)

    revenue_adj = Decimal("0.00")
    expense_adj = Decimal("0.00")
    sold_adj = 0
    for c in db.scalars(stmt).all():
        if c.locked and c.actual_revenue is not None:
            act_rev = Decimal(str(c.actual_revenue))
            non_borrowed_rev = recorded_paid_revenue_on(db, c.business_date)
            all_paid_rev = total_paid_revenue_with_borrowed_on(db, c.business_date)
            # If actual_revenue was simply auto-filled with the day's recorded revenue, no manual override occurred
            if act_rev != non_borrowed_rev and act_rev != all_paid_rev:
                revenue_adj += act_rev - non_borrowed_rev
        if c.actual_expenses is not None:
            act_exp = Decimal(str(c.actual_expenses))
            non_borrowed_exp = recorded_expenses_on(db, c.business_date)
            all_incurred_exp = total_incurred_expenses_on(db, c.business_date)
            if c.has_manual_adjustments:
                expense_adj += act_exp - non_borrowed_exp
            elif act_exp != non_borrowed_exp and act_exp != all_incurred_exp:
                expense_adj += act_exp - non_borrowed_exp
        if c.actual_sold_eggs is not None:
            sold_adj += int(c.actual_sold_eggs) - recorded_sold_eggs_on(db, c.business_date)
    return revenue_adj, expense_adj, sold_adj


def get_manual_egg_adjustments(
    db: Session,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Tuple[int, int]:
    """Returns (received_adj, sold_adj) across locked or manually-adjusted days in [start_date, end_date]."""
    stmt = select(DailyClosing).where(
        or_(DailyClosing.locked.is_(True), DailyClosing.has_manual_adjustments.is_(True)),
        or_(
            DailyClosing.actual_received_eggs.isnot(None),
            DailyClosing.actual_sold_eggs.isnot(None),
        ),
    )
    if start_date is not None:
        stmt = stmt.where(DailyClosing.business_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(DailyClosing.business_date <= end_date)

    received_adj = 0
    sold_adj = 0
    for c in db.scalars(stmt).all():
        if c.actual_received_eggs is not None:
            received_adj += int(c.actual_received_eggs) - recorded_received_eggs_on(db, c.business_date)
        if c.actual_sold_eggs is not None:
            sold_adj += int(c.actual_sold_eggs) - recorded_sold_eggs_on(db, c.business_date)
    return received_adj, sold_adj


def get_manual_egg_net_delta(
    db: Session,
    start_date_inclusive: Optional[date] = None,
    start_date_exclusive: Optional[date] = None,
    end_date_inclusive: Optional[date] = None,
    end_date_exclusive: Optional[date] = None,
    exclude_locked_counted: bool = True,
) -> int:
    """Returns net egg stock delta = sum((actual_received - rec_received) - (actual_sold - rec_sold))
    for days with active manual egg overrides."""
    stmt = select(DailyClosing).where(
        or_(DailyClosing.locked.is_(True), DailyClosing.has_manual_adjustments.is_(True)),
        or_(
            DailyClosing.actual_received_eggs.isnot(None),
            DailyClosing.actual_sold_eggs.isnot(None),
        ),
    )
    if start_date_inclusive is not None:
        stmt = stmt.where(DailyClosing.business_date >= start_date_inclusive)
    if start_date_exclusive is not None:
        stmt = stmt.where(DailyClosing.business_date > start_date_exclusive)
    if end_date_inclusive is not None:
        stmt = stmt.where(DailyClosing.business_date <= end_date_inclusive)
    if end_date_exclusive is not None:
        stmt = stmt.where(DailyClosing.business_date < end_date_exclusive)

    net_delta = 0
    for c in db.scalars(stmt).all():
        if exclude_locked_counted and c.locked and c.counted_eggs is not None:
            continue
        if c.actual_received_eggs is not None:
            net_delta += int(c.actual_received_eggs) - recorded_received_eggs_on(db, c.business_date)
        if c.actual_sold_eggs is not None:
            net_delta -= int(c.actual_sold_eggs) - recorded_sold_eggs_on(db, c.business_date)
    return net_delta


def calculate_all_time_net_cash_flow(db: Session, up_to_date: Optional[date] = None) -> Decimal:
    """Calculates all-time paid sales revenue (and net cash lent/repaid for money-only loans)
    minus all-time non-voided paid expenses (excluding beginning_money),
    corrected by reconciled actual figures on locked days, optionally restricted to dates <= up_to_date."""
    sales_stmt = select(
        func.coalesce(
            func.sum(_event_net_cash_effect_expr()),
            0,
        )
    ).where(EggEvent.voided.is_(False))
    if up_to_date is not None:
        sales_stmt = sales_stmt.where(EggEvent.business_date <= up_to_date)
    paid_sales = db.scalar(sales_stmt) or 0

    exp_stmt = select(func.coalesce(func.sum(_expense_paid_amount_expr()), 0)).where(
        Expense.voided.is_(False),
    )
    if up_to_date is not None:
        exp_stmt = exp_stmt.where(Expense.business_date <= up_to_date)
    all_expenses = db.scalar(exp_stmt) or 0

    revenue_adj, expense_adj, _ = get_reconciliation_adjustments(db, end_date=up_to_date)
    return (Decimal(str(paid_sales)) + revenue_adj) - (Decimal(str(all_expenses)) + expense_adj)


def _net_egg_change_case():
    return case(
        (EggEvent.type == "received", EggEvent.eggs),
        (EggEvent.type == "sold", -EggEvent.eggs),
        else_=0,
    )


def calculate_all_time_net_egg_change(db: Session, up_to_date: Optional[date] = None) -> int:
    """Calculates all-time net egg change (received - sold, excluding voided and exclude_from_stock),
    plus any manual day received/sold adjustments, optionally restricted to dates <= up_to_date."""
    stmt = select(func.coalesce(func.sum(_net_egg_change_case()), 0)).where(
        EggEvent.voided.is_(False),
        EggEvent.exclude_from_stock.is_(False),
    )
    if up_to_date is not None:
        stmt = stmt.where(EggEvent.business_date <= up_to_date)
    raw_net = int(db.scalar(stmt) or 0)
    manual_delta = get_manual_egg_net_delta(db, end_date_inclusive=up_to_date, exclude_locked_counted=False)
    return raw_net + manual_delta


def calculate_opening_stock(db: Session, target_date: date) -> int:
    """Calculates the stock at the start of target_date.

    1. If target_date itself has an explicit opening_override in DailyClosing, return it directly.
    2. Otherwise, if a prior day (< target_date) has either a locked physical count or an explicit
       opening_override, use the most recent one as the anchor.
    3. Otherwise accumulate from setting.beginning_eggs."""
    direct = db.get(DailyClosing, target_date)
    if direct is not None and direct.opening_override is not None:
        return int(direct.opening_override)

    anchor = db.scalar(
        select(DailyClosing)
        .where(
            DailyClosing.business_date < target_date,
            or_(
                and_(DailyClosing.locked.is_(True), DailyClosing.counted_eggs.isnot(None)),
                DailyClosing.opening_override.isnot(None),
            ),
        )
        .order_by(DailyClosing.business_date.desc())
        .limit(1)
    )

    if anchor is not None:
        if anchor.locked and anchor.counted_eggs is not None:
            stmt = select(func.coalesce(func.sum(_net_egg_change_case()), 0)).where(
                EggEvent.business_date > anchor.business_date,
                EggEvent.business_date < target_date,
                EggEvent.voided.is_(False),
                EggEvent.exclude_from_stock.is_(False),
            )
            manual_delta = get_manual_egg_net_delta(
                db,
                start_date_exclusive=anchor.business_date,
                end_date_exclusive=target_date,
            )
            return int(anchor.counted_eggs) + int(db.scalar(stmt) or 0) + manual_delta
        elif anchor.opening_override is not None:
            stmt = select(func.coalesce(func.sum(_net_egg_change_case()), 0)).where(
                EggEvent.business_date >= anchor.business_date,
                EggEvent.business_date < target_date,
                EggEvent.voided.is_(False),
                EggEvent.exclude_from_stock.is_(False),
            )
            manual_delta = get_manual_egg_net_delta(
                db,
                start_date_inclusive=anchor.business_date,
                end_date_exclusive=target_date,
            )
            return int(anchor.opening_override) + int(db.scalar(stmt) or 0) + manual_delta

    first_override = get_first_opening_override(db)

    # Net change for all dates < target_date (excluding historical debt entries marked exclude_from_stock)
    stmt = select(func.coalesce(func.sum(_net_egg_change_case()), 0)).where(
        EggEvent.business_date < target_date,
        EggEvent.voided.is_(False),
        EggEvent.exclude_from_stock.is_(False),
    )
    prior_net_change = db.scalar(stmt) or 0
    manual_delta = get_manual_egg_net_delta(db, end_date_exclusive=target_date)
    return first_override + prior_net_change + manual_delta


def calculate_closing_stock(db: Session, target_date: date) -> int:
    """Calculates the stock at the end of target_date (after target_date's received - sold,
    or locked physical count on target_date)."""
    closing_rec = db.get(DailyClosing, target_date)
    if closing_rec is not None and closing_rec.locked and closing_rec.counted_eggs is not None:
        return int(closing_rec.counted_eggs)

    opening = calculate_opening_stock(db, target_date)
    stmt = select(func.coalesce(func.sum(_net_egg_change_case()), 0)).where(
        EggEvent.business_date == target_date,
        EggEvent.voided.is_(False),
        EggEvent.exclude_from_stock.is_(False),
    )
    day_net = int(db.scalar(stmt) or 0)
    manual_delta = get_manual_egg_net_delta(
        db,
        start_date_inclusive=target_date,
        end_date_inclusive=target_date,
    )
    return opening + day_net + manual_delta


def calculate_daily_book(db: Session, target_date: date) -> Dict[str, Any]:
    """Computes the full daily book for target_date according to the paper-book order."""
    opening = calculate_opening_stock(db, target_date)
    beginning_money = get_beginning_money(db)

    # Check if opening stock is anchored by an explicit override or an earlier locked day's physical count
    direct = db.get(DailyClosing, target_date)
    if direct is not None and direct.opening_override is not None:
        opening_anchor_date = target_date
        opening_anchor_eggs = int(direct.opening_override)
    else:
        anchor = db.scalar(
            select(DailyClosing)
            .where(
                DailyClosing.business_date < target_date,
                or_(
                    and_(DailyClosing.locked.is_(True), DailyClosing.counted_eggs.isnot(None)),
                    DailyClosing.opening_override.isnot(None),
                ),
            )
            .order_by(DailyClosing.business_date.desc())
            .limit(1)
        )
        opening_anchor_date = anchor.business_date if anchor else None
        if anchor:
            opening_anchor_eggs = (
                int(anchor.counted_eggs)
                if (anchor.locked and anchor.counted_eggs is not None)
                else int(anchor.opening_override or 0)
            )
        else:
            opening_anchor_eggs = None

    # Egg events aggregates for target_date
    # Physical stock counts exclude events where exclude_from_stock is True
    events_stmt = select(
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "received", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("gotten"),
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "cracked", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("cracked"),
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "sold", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("sold"),
        func.coalesce(
            func.sum(_event_paid_amount_expr()),
            0,
        ).label("revenue"),
        func.coalesce(
            func.sum(_event_unpaid_amount_expr()),
            0,
        ).label("borrowed_amount"),
    ).where(
        EggEvent.business_date == target_date,
        EggEvent.voided.is_(False),
    )
    event_row = db.execute(events_stmt).one()
    gotten = int(event_row.gotten)
    cracked = int(event_row.cracked)
    sold = int(event_row.sold)
    revenue = Decimal(str(event_row.revenue))
    borrowed_amount = Decimal(str(event_row.borrowed_amount))
    total_sales_amount = revenue + borrowed_amount

    # Category mapping conditions supporting legacy 'borrowed' with smart name detection
    is_feed = or_(
        Expense.category == "feed",
        and_(Expense.category == "borrowed", func.lower(Expense.name).like("%feed%")),
    )
    is_crates = or_(
        Expense.category == "crates",
        and_(Expense.category == "borrowed", func.lower(Expense.name).like("%crate%")),
    )
    is_other = or_(
        Expense.category == "other",
        and_(
            Expense.category == "borrowed",
            not_(func.lower(Expense.name).like("%feed%")),
            not_(func.lower(Expense.name).like("%crate%")),
        ),
    )

    # Expenses aggregates for target_date:
    # Feed and Crates include ALL purchases (paid + borrowed). Cash spent only deducts paid portion.
    expenses_stmt = select(
        func.coalesce(func.sum(case((is_feed, _expense_paid_amount_expr()), else_=0)), 0).label("feed_paid"),
        func.coalesce(func.sum(case((is_feed, _expense_unpaid_amount_expr()), else_=0)), 0).label("feed_borrowed"),
        func.coalesce(func.sum(case((is_crates, _expense_paid_amount_expr()), else_=0)), 0).label("crates_paid"),
        func.coalesce(func.sum(case((is_crates, _expense_unpaid_amount_expr()), else_=0)), 0).label("crates_borrowed"),
        func.coalesce(func.sum(case((is_other, _expense_paid_amount_expr()), else_=0)), 0).label("other_paid"),
        func.coalesce(func.sum(case((is_other, _expense_unpaid_amount_expr()), else_=0)), 0).label("other_borrowed"),
    ).where(
        Expense.business_date == target_date,
        Expense.voided.is_(False),
    )
    expense_row = db.execute(expenses_stmt).one()
    feed_paid = Decimal(str(expense_row.feed_paid))
    feed_borrowed = Decimal(str(expense_row.feed_borrowed))
    feed = feed_paid + feed_borrowed

    crates_paid = Decimal(str(expense_row.crates_paid))
    crates_borrowed = Decimal(str(expense_row.crates_borrowed))
    crates = crates_paid + crates_borrowed

    other_paid = Decimal(str(expense_row.other_paid))
    other_borrowed = Decimal(str(expense_row.other_borrowed))
    other = other_paid + other_borrowed

    total_expenses = feed + crates + other
    cash_spent = feed_paid + crates_paid + other_paid
    borrowed_expenses_unpaid = feed_borrowed + crates_borrowed + other_borrowed
    borrowed_expenses_paid = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(_expense_paid_amount_expr()), 0)).where(
                    Expense.business_date == target_date,
                    Expense.voided.is_(False),
                    Expense.is_borrowed.is_(True),
                )
            )
            or 0
        )
    )

    unpaid_borrowed_expenses_all_time = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(_expense_unpaid_amount_expr()), 0)).where(
                    Expense.voided.is_(False),
                )
            )
            or 0
        )
    )

    closing = opening + gotten - sold
    net_margin = revenue - cash_spent
    projected_net_margin = total_sales_amount - total_expenses

    # Check daily closing status and reconciliation / manual overrides
    closing_record = db.get(DailyClosing, target_date)
    recorded_gotten = gotten
    recorded_revenue = revenue
    recorded_expenses = total_expenses
    recorded_sold = sold
    computed_closing = closing
    actual_received_eggs = None
    actual_revenue = None
    actual_expenses = None
    actual_sold_eggs = None
    reconciled = False

    if closing_record and (closing_record.locked or closing_record.has_manual_adjustments):
        if closing_record.actual_received_eggs is not None:
            actual_received_eggs = closing_record.actual_received_eggs
            gotten = actual_received_eggs
            reconciled = True
        if closing_record.actual_sold_eggs is not None:
            actual_sold_eggs = closing_record.actual_sold_eggs
            sold = actual_sold_eggs
            reconciled = True
        if closing_record.actual_expenses is not None:
            actual_expenses = closing_record.actual_expenses
            total_expenses = actual_expenses
            cash_spent = actual_expenses
            reconciled = True
        if closing_record.locked and closing_record.actual_revenue is not None:
            actual_revenue = closing_record.actual_revenue
            revenue = actual_revenue
            reconciled = True

        if closing_record.locked and closing_record.counted_eggs is not None:
            closing = closing_record.counted_eggs
            reconciled = True
        else:
            closing = opening + gotten - sold

        total_sales_amount = revenue + borrowed_amount
        net_margin = revenue - cash_spent
        projected_net_margin = total_sales_amount - total_expenses

    # Aggregates by worker
    worker_stmt = select(
        User.id.label("user_id"),
        User.name.label("user_name"),
        func.coalesce(func.sum(case((EggEvent.type == "sold", EggEvent.eggs), else_=0)), 0).label("sold_eggs"),
        func.coalesce(
            func.sum(_event_paid_amount_expr()),
            0,
        ).label("sold_amount"),
        func.coalesce(
            func.sum(_event_unpaid_amount_expr()),
            0,
        ).label("borrowed_amount"),
    ).join(User, EggEvent.user_id == User.id).where(
        EggEvent.business_date == target_date,
        EggEvent.voided.is_(False),
    ).group_by(User.id, User.name)
    workers_rows = db.execute(worker_stmt).all()
    by_worker: List[Dict[str, Any]] = [
        {
            "user_id": r.user_id,
            "user_name": r.user_name,
            "sold_eggs": int(r.sold_eggs),
            "sold_amount": Decimal(str(r.sold_amount)),
            "borrowed_amount": Decimal(str(r.borrowed_amount)),
        }
        for r in workers_rows
    ]

    # Unique staff names who logged entries on target_date
    event_users = select(User.name).join(EggEvent, EggEvent.user_id == User.id).where(
        EggEvent.business_date == target_date,
        EggEvent.voided.is_(False),
    )
    expense_users = select(User.name).join(Expense, Expense.created_by == User.id).where(
        Expense.business_date == target_date,
        Expense.voided.is_(False),
    )
    logged_by_query = event_users.union(expense_users)
    logged_by_names = sorted(list(set(db.scalars(logged_by_query).all())))

    return {
        "business_date": target_date,
        "opening": opening,
        "gotten": gotten,
        "cracked": cracked,
        "sold": sold,
        "closing": closing,
        "beginning_money": beginning_money,
        "revenue": revenue,
        "borrowed_amount": borrowed_amount,
        "total_sales_amount": total_sales_amount,
        "feed": feed,
        "crates": crates,
        "other": other,
        "feed_paid": feed_paid,
        "feed_borrowed": feed_borrowed,
        "crates_paid": crates_paid,
        "crates_borrowed": crates_borrowed,
        "other_paid": other_paid,
        "other_borrowed": other_borrowed,
        "cash_spent": cash_spent,
        "borrowed_expenses_paid": borrowed_expenses_paid,
        "borrowed_expenses_unpaid": borrowed_expenses_unpaid,
        "unpaid_borrowed_expenses_all_time": unpaid_borrowed_expenses_all_time,
        "total_expenses": total_expenses,
        "net_margin": net_margin,
        "projected_net_margin": projected_net_margin,
        "locked": closing_record.locked if closing_record else False,
        "has_manual_adjustments": bool(closing_record.has_manual_adjustments) if closing_record else False,
        "counted_eggs": closing_record.counted_eggs if closing_record else None,
        "actual_received_eggs": actual_received_eggs,
        "actual_revenue": actual_revenue,
        "actual_expenses": actual_expenses,
        "actual_sold_eggs": actual_sold_eggs,
        "recorded_gotten": recorded_gotten,
        "recorded_revenue": recorded_revenue,
        "recorded_expenses": recorded_expenses,
        "recorded_sold": recorded_sold,
        "computed_closing": computed_closing,
        "reconciled": reconciled,
        "closed_at": closing_record.closed_at if closing_record else None,
        "by_worker": by_worker,
        "logged_by": logged_by_names,
        "opening_anchor_date": opening_anchor_date,
        "opening_anchor_eggs": opening_anchor_eggs,
    }


def calculate_period_summary(
    db: Session,
    start_date: date,
    end_date: date,
    period_name: str = "custom",
) -> Dict[str, Any]:
    """Computes aggregated book figures across a date range [start_date, end_date],
    including present money vs projected money when borrowed sales are paid."""
    opening_eggs = calculate_opening_stock(db, start_date)
    beginning_money = get_beginning_money(db)

    events_stmt = select(
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "received", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("gotten_eggs"),
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "cracked", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("cracked_eggs"),
        func.coalesce(
            func.sum(
                case(
                    (and_(EggEvent.type == "sold", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                    else_=0,
                )
            ),
            0,
        ).label("sold_eggs"),
        func.coalesce(
            func.sum(_event_paid_amount_expr()),
            0,
        ).label("cash_revenue"),
        func.coalesce(
            func.sum(_event_unpaid_amount_expr()),
            0,
        ).label("borrowed_unpaid_amount"),
        func.coalesce(
            func.sum(
                case(
                    (
                        and_(
                            EggEvent.type == "sold",
                            EggEvent.is_borrowed.is_(True),
                        ),
                        _event_paid_amount_expr(),
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("borrowed_paid_amount"),
    ).where(
        EggEvent.business_date >= start_date,
        EggEvent.business_date <= end_date,
        EggEvent.voided.is_(False),
    )
    ev_row = db.execute(events_stmt).one()
    gotten_eggs = int(ev_row.gotten_eggs)
    cracked_eggs = int(ev_row.cracked_eggs)
    sold_eggs = int(ev_row.sold_eggs)
    cash_revenue = Decimal(str(ev_row.cash_revenue))
    borrowed_unpaid_amount = Decimal(str(ev_row.borrowed_unpaid_amount))
    borrowed_paid_amount = Decimal(str(ev_row.borrowed_paid_amount))
    total_sales_amount = cash_revenue + borrowed_unpaid_amount

    # Category mapping conditions supporting legacy 'borrowed' with smart name detection
    is_feed = or_(
        Expense.category == "feed",
        and_(Expense.category == "borrowed", func.lower(Expense.name).like("%feed%")),
    )
    is_crates = or_(
        Expense.category == "crates",
        and_(Expense.category == "borrowed", func.lower(Expense.name).like("%crate%")),
    )
    is_other = or_(
        Expense.category == "other",
        and_(
            Expense.category == "borrowed",
            not_(func.lower(Expense.name).like("%feed%")),
            not_(func.lower(Expense.name).like("%crate%")),
        ),
    )

    expenses_stmt = select(
        func.coalesce(func.sum(case((is_feed, _expense_paid_amount_expr()), else_=0)), 0).label("feed_paid"),
        func.coalesce(func.sum(case((is_feed, _expense_unpaid_amount_expr()), else_=0)), 0).label("feed_borrowed"),
        func.coalesce(func.sum(case((is_crates, _expense_paid_amount_expr()), else_=0)), 0).label("crates_paid"),
        func.coalesce(func.sum(case((is_crates, _expense_unpaid_amount_expr()), else_=0)), 0).label("crates_borrowed"),
        func.coalesce(func.sum(case((is_other, _expense_paid_amount_expr()), else_=0)), 0).label("other_paid"),
        func.coalesce(func.sum(case((is_other, _expense_unpaid_amount_expr()), else_=0)), 0).label("other_borrowed"),
    ).where(
        Expense.business_date >= start_date,
        Expense.business_date <= end_date,
        Expense.voided.is_(False),
    )
    exp_row = db.execute(expenses_stmt).one()
    feed_paid = Decimal(str(exp_row.feed_paid))
    feed_borrowed = Decimal(str(exp_row.feed_borrowed))
    feed_expenses = feed_paid + feed_borrowed

    crates_paid = Decimal(str(exp_row.crates_paid))
    crates_borrowed = Decimal(str(exp_row.crates_borrowed))
    crates_expenses = crates_paid + crates_borrowed

    other_paid = Decimal(str(exp_row.other_paid))
    other_borrowed = Decimal(str(exp_row.other_borrowed))
    other_expenses = other_paid + other_borrowed

    total_expenses = feed_expenses + crates_expenses + other_expenses
    cash_spent = feed_paid + crates_paid + other_paid
    borrowed_expenses_unpaid = feed_borrowed + crates_borrowed + other_borrowed
    borrowed_expenses_paid = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(_expense_paid_amount_expr()), 0)).where(
                    Expense.business_date >= start_date,
                    Expense.business_date <= end_date,
                    Expense.voided.is_(False),
                    Expense.is_borrowed.is_(True),
                )
            )
            or 0
        )
    )

    unpaid_borrowed_expenses_all_time = Decimal(
        str(
            db.scalar(
                select(func.coalesce(func.sum(_expense_unpaid_amount_expr()), 0)).where(
                    Expense.voided.is_(False),
                )
            )
            or 0
        )
    )

    # Apply reconciliation & manual overrides within the period [start_date, end_date].
    # Physical count differences are shown separately as stock_adjustment_eggs so
    # Opening + Added - Sold (+/- adjustment) = Remaining.
    revenue_adj, expense_adj, _sold_adj = get_reconciliation_adjustments(db, start_date, end_date)
    received_adj, sold_adj = get_manual_egg_adjustments(db, start_date, end_date)
    gotten_eggs = gotten_eggs + received_adj
    sold_eggs = sold_eggs + sold_adj
    cash_revenue = cash_revenue + revenue_adj
    total_expenses = total_expenses + expense_adj
    cash_spent = cash_spent + expense_adj

    closing_eggs = calculate_closing_stock(db, end_date)
    stock_adjustment_eggs = closing_eggs - (opening_eggs + gotten_eggs - sold_eggs)

    # Fetch borrowed sales made within the selected period
    borrowed_stmt = (
        select(EggEvent, User.name.label("user_name"))
        .join(User, EggEvent.user_id == User.id)
        .where(
            EggEvent.type == "sold",
            EggEvent.is_borrowed.is_(True),
            EggEvent.voided.is_(False),
            EggEvent.business_date >= start_date,
            EggEvent.business_date <= end_date,
        )
        .order_by(EggEvent.paid.asc(), EggEvent.occurred_at.desc(), EggEvent.id.desc())
    )
    borrowed_rows = db.execute(borrowed_stmt).all()

    def _event_unpaid_val(ev: EggEvent) -> Decimal:
        if ev.paid:
            return Decimal("0.00")
        tot = Decimal(str(ev.amount or 0))
        paid_so_far = Decimal(str(ev.amount_paid)) if ev.amount_paid is not None else Decimal("0.00")
        return max(Decimal("0.00"), tot - paid_so_far)

    def _event_paid_val(ev: EggEvent) -> Decimal:
        tot = Decimal(str(ev.amount or 0))
        if ev.amount_paid is not None:
            return min(tot, max(Decimal("0.00"), Decimal(str(ev.amount_paid))))
        return tot if ev.paid else Decimal("0.00")

    def _expense_unpaid_val(exp: Expense) -> Decimal:
        if exp.paid:
            return Decimal("0.00")
        tot = Decimal(str(exp.amount or 0))
        paid_so_far = Decimal(str(exp.amount_paid)) if exp.amount_paid is not None else Decimal("0.00")
        return max(Decimal("0.00"), tot - paid_so_far)

    def _expense_paid_val(exp: Expense) -> Decimal:
        tot = Decimal(str(exp.amount or 0))
        if exp.amount_paid is not None:
            return min(tot, max(Decimal("0.00"), Decimal(str(exp.amount_paid))))
        return tot if exp.paid else Decimal("0.00")

    # Unpaid borrowed amount for the period (matches the unpaid rows shown in borrowed_sales)
    borrowed_unpaid_amount = sum(
        (_event_unpaid_val(r.EggEvent) for r in borrowed_rows),
        Decimal("0.00"),
    )
    total_sales_amount = cash_revenue + borrowed_unpaid_amount

    # All open (unpaid) credit regardless of period, so admin is reminded of older debt
    unpaid_borrowed_all_time = Decimal(str(db.scalar(
        select(func.coalesce(func.sum(_event_unpaid_amount_expr()), 0)).where(
            EggEvent.type == "sold",
            EggEvent.is_borrowed.is_(True),
            EggEvent.paid.is_(False),
            EggEvent.voided.is_(False),
        )
    ) or 0))
    unpaid_borrowed_outside_period = max(Decimal("0.00"), unpaid_borrowed_all_time - borrowed_unpaid_amount)

    # Money on hand at the end of the selected period
    # (beginning_money + paid sales - expenses for all dates up to end_date)
    money_left_present = beginning_money + calculate_all_time_net_cash_flow(db, up_to_date=end_date)
    money_left_with_borrowed = money_left_present + borrowed_unpaid_amount

    # Load payments map for borrowed events and expenses
    borrowed_event_ids = [r.EggEvent.id for r in borrowed_rows]
    event_payments_map: Dict[int, List[Dict[str, Any]]] = {}
    if borrowed_event_ids:
        ep_rows = db.execute(
            select(DebtPayment, User.name.label("creator_name"))
            .outerjoin(User, DebtPayment.created_by == User.id)
            .where(DebtPayment.event_id.in_(borrowed_event_ids))
            .order_by(DebtPayment.created_at.desc(), DebtPayment.id.desc())
        ).all()
        for p in ep_rows:
            eid = p.DebtPayment.event_id
            if eid is not None:
                event_payments_map.setdefault(eid, []).append({
                    "id": p.DebtPayment.id,
                    "event_id": p.DebtPayment.event_id,
                    "expense_id": p.DebtPayment.expense_id,
                    "amount": p.DebtPayment.amount,
                    "payment_date": p.DebtPayment.payment_date,
                    "note": p.DebtPayment.note,
                    "created_by": p.DebtPayment.created_by,
                    "created_by_name": p.creator_name,
                    "created_at": p.DebtPayment.created_at,
                })

    borrowed_sales = [
        {
            "id": r.EggEvent.id,
            "user_id": r.EggEvent.user_id,
            "user_name": r.user_name,
            "type": r.EggEvent.type,
            "eggs": r.EggEvent.eggs,
            "amount": r.EggEvent.amount,
            "is_borrowed": r.EggEvent.is_borrowed,
            "paid": r.EggEvent.paid,
            "amount_paid": r.EggEvent.amount_paid,
            "paid_by": r.EggEvent.paid_by,
            "paid_at": r.EggEvent.paid_at,
            "exclude_from_stock": r.EggEvent.exclude_from_stock,
            "note": r.EggEvent.note,
            "occurred_at": r.EggEvent.occurred_at,
            "business_date": r.EggEvent.business_date,
            "voided": r.EggEvent.voided,
            "voided_by": r.EggEvent.voided_by,
            "voided_at": r.EggEvent.voided_at,
            "idempotency_key": r.EggEvent.idempotency_key,
            "created_at": r.EggEvent.created_at,
            "payments": event_payments_map.get(r.EggEvent.id, []),
        }
        for r in borrowed_rows
    ]

    # --- Itemized Expenses with Names, Quantities & Logged-by Staff ---
    exp_item_stmt = (
        select(Expense, User.name.label("creator_name"))
        .join(User, Expense.created_by == User.id)
        .where(
            Expense.business_date >= start_date,
            Expense.business_date <= end_date,
            Expense.voided.is_(False),
        )
        .order_by(Expense.business_date.desc(), Expense.id.desc())
    )
    exp_item_rows = db.execute(exp_item_stmt).all()

    borrowed_expense_ids = [
        r.Expense.id
        for r in exp_item_rows
        if (r.Expense.is_borrowed or r.Expense.category == "borrowed" or not r.Expense.paid)
    ]
    expense_payments_map: Dict[int, List[Dict[str, Any]]] = {}
    if borrowed_expense_ids:
        x_rows = db.execute(
            select(DebtPayment, User.name.label("creator_name"))
            .outerjoin(User, DebtPayment.created_by == User.id)
            .where(DebtPayment.expense_id.in_(borrowed_expense_ids))
            .order_by(DebtPayment.created_at.desc(), DebtPayment.id.desc())
        ).all()
        for p in x_rows:
            xid = p.DebtPayment.expense_id
            if xid is not None:
                expense_payments_map.setdefault(xid, []).append({
                    "id": p.DebtPayment.id,
                    "event_id": p.DebtPayment.event_id,
                    "expense_id": p.DebtPayment.expense_id,
                    "amount": p.DebtPayment.amount,
                    "payment_date": p.DebtPayment.payment_date,
                    "note": p.DebtPayment.note,
                    "created_by": p.DebtPayment.created_by,
                    "created_by_name": p.creator_name,
                    "created_at": p.DebtPayment.created_at,
                })

    expense_items = [
        {
            "id": r.Expense.id,
            "business_date": r.Expense.business_date,
            "category": r.Expense.category,
            "name": r.Expense.name,
            "quantity": r.Expense.quantity,
            "amount": Decimal(str(r.Expense.amount)),
            "is_borrowed": bool(r.Expense.is_borrowed or r.Expense.category == "borrowed" or not r.Expense.paid),
            "paid": bool(r.Expense.paid),
            "amount_paid": r.Expense.amount_paid,
            "paid_by": r.Expense.paid_by,
            "paid_at": r.Expense.paid_at,
            "created_by_name": r.creator_name,
            "created_at": r.Expense.created_at,
        }
        for r in exp_item_rows
    ]

    borrowed_expenses = [
        {
            "id": r.Expense.id,
            "category": r.Expense.category,
            "name": r.Expense.name,
            "quantity": r.Expense.quantity,
            "amount": Decimal(str(r.Expense.amount)),
            "is_borrowed": bool(r.Expense.is_borrowed or r.Expense.category == "borrowed" or not r.Expense.paid),
            "paid": bool(r.Expense.paid),
            "amount_paid": r.Expense.amount_paid,
            "paid_by": r.Expense.paid_by,
            "paid_at": r.Expense.paid_at,
            "business_date": r.Expense.business_date,
            "created_by": r.Expense.created_by,
            "created_by_name": r.creator_name,
            "voided": r.Expense.voided,
            "voided_by": r.Expense.voided_by,
            "voided_at": r.Expense.voided_at,
            "created_at": r.Expense.created_at,
            "payments": expense_payments_map.get(r.Expense.id, []),
        }
        for r in exp_item_rows
        if (r.Expense.is_borrowed or r.Expense.category == "borrowed" or not r.Expense.paid)
    ]
    borrowed_expenses.sort(key=lambda x: (x["paid"], -x["id"]))

    # --- Itemized Sales & Financial Transactions with Logged-by Staff ---
    sales_stmt = (
        select(EggEvent, User.name.label("user_name"))
        .join(User, EggEvent.user_id == User.id)
        .where(
            EggEvent.type == "sold",
            EggEvent.business_date >= start_date,
            EggEvent.business_date <= end_date,
            EggEvent.voided.is_(False),
        )
        .order_by(EggEvent.occurred_at.desc(), EggEvent.id.desc())
    )
    sales_rows = db.execute(sales_stmt).all()

    setting = db.get(Setting, 1)
    per_crate = setting.eggs_per_crate if setting else 30

    tx_items = []
    for r in sales_rows:
        is_borrowed_unpaid = r.EggEvent.is_borrowed and not r.EggEvent.paid
        paid_val = _event_paid_val(r.EggEvent)
        unpaid_val = _event_unpaid_val(r.EggEvent)
        crates_count = r.EggEvent.eggs // per_crate if r.EggEvent.eggs else None
        status_suffix = (
            f" (Partially Paid: {paid_val} paid, {unpaid_val} left)"
            if (is_borrowed_unpaid and paid_val > 0)
            else ""
        )
        tx_items.append({
            "id": f"event-{r.EggEvent.id}",
            "kind": "sale_borrowed" if is_borrowed_unpaid else "sale_cash",
            "business_date": r.EggEvent.business_date,
            "occurred_at": r.EggEvent.occurred_at,
            "title": (f"Credit Sale ({r.EggEvent.note or 'Customer'})" if is_borrowed_unpaid else f"Paid Sale ({r.EggEvent.note or 'Customer'})") + status_suffix,
            "description": r.EggEvent.note,
            "amount": Decimal(str(r.EggEvent.amount or 0)),
            "is_cash_in": not is_borrowed_unpaid or paid_val > 0,
            "user_name": r.user_name,
            "crates": crates_count,
            "eggs": r.EggEvent.eggs,
            "paid": r.EggEvent.paid,
        })

    for r in exp_item_rows:
        cat_label = (
            "Feed"
            if r.Expense.category == "feed"
            else "Crates"
            if r.Expense.category == "crates"
            else "Borrowed Expense"
            if (r.Expense.category == "borrowed" or r.Expense.is_borrowed or not r.Expense.paid)
            else "Expense"
        )
        exp_paid_val = _expense_paid_val(r.Expense)
        exp_unpaid_val = _expense_unpaid_val(r.Expense)
        exp_suffix = (
            f" (Partially Paid: {exp_paid_val} paid, {exp_unpaid_val} left)"
            if (not r.Expense.paid and exp_paid_val > 0)
            else (" (Unpaid — Not Deducted)" if not r.Expense.paid else "")
        )
        tx_items.append({
            "id": f"expense-{r.Expense.id}",
            "kind": f"expense_{r.Expense.category}",
            "business_date": r.Expense.business_date,
            "occurred_at": r.Expense.created_at,
            "title": f"{cat_label}: {r.Expense.name}" + exp_suffix,
            "description": r.Expense.quantity,
            "amount": Decimal(str(r.Expense.amount)),
            "is_cash_in": False,
            "user_name": r.creator_name,
            "crates": None,
            "eggs": None,
            "paid": bool(r.Expense.paid),
        })

    tx_items.sort(key=lambda x: (x["business_date"], x["occurred_at"]), reverse=True)

    # --- Day-by-Day Financial Breakdown (Money We Had on Each Day of the Week) ---
    daily_sales: Dict[date, Dict[str, Any]] = {}
    for r in sales_rows:
        bd = r.EggEvent.business_date
        if bd not in daily_sales:
            daily_sales[bd] = {"cash": Decimal("0.00"), "borrowed": Decimal("0.00"), "count": 0, "users": set()}
        daily_sales[bd]["cash"] += _event_paid_val(r.EggEvent)
        if r.EggEvent.is_borrowed:
            daily_sales[bd]["borrowed"] += _event_unpaid_val(r.EggEvent)
        daily_sales[bd]["count"] += 1
        if r.user_name:
            daily_sales[bd]["users"].add(r.user_name)

    daily_exps: Dict[date, Dict[str, Any]] = {}
    for r in exp_item_rows:
        bd = r.Expense.business_date
        if bd not in daily_exps:
            daily_exps[bd] = {
                "feed": Decimal("0.00"),
                "feed_paid": Decimal("0.00"),
                "feed_borrowed": Decimal("0.00"),
                "crates": Decimal("0.00"),
                "crates_paid": Decimal("0.00"),
                "crates_borrowed": Decimal("0.00"),
                "other": Decimal("0.00"),
                "other_paid": Decimal("0.00"),
                "other_borrowed": Decimal("0.00"),
                "cash_spent": Decimal("0.00"),
                "borrowed_paid": Decimal("0.00"),
                "borrowed_unpaid": Decimal("0.00"),
                "count": 0,
                "users": set(),
            }
        cat = r.Expense.category
        name_lower = (r.Expense.name or "").lower()
        if cat == "borrowed":
            if "feed" in name_lower:
                cat = "feed"
            elif "crate" in name_lower:
                cat = "crates"
            else:
                cat = "other"

        amt = Decimal(str(r.Expense.amount))
        paid_part = _expense_paid_val(r.Expense)
        unpaid_part = _expense_unpaid_val(r.Expense)
        if cat == "feed":
            daily_exps[bd]["feed"] += amt
            daily_exps[bd]["feed_paid"] += paid_part
            daily_exps[bd]["feed_borrowed"] += unpaid_part
        elif cat == "crates":
            daily_exps[bd]["crates"] += amt
            daily_exps[bd]["crates_paid"] += paid_part
            daily_exps[bd]["crates_borrowed"] += unpaid_part
        else:
            daily_exps[bd]["other"] += amt
            daily_exps[bd]["other_paid"] += paid_part
            daily_exps[bd]["other_borrowed"] += unpaid_part

        daily_exps[bd]["cash_spent"] += paid_part
        if r.Expense.is_borrowed:
            daily_exps[bd]["borrowed_paid"] += paid_part
        daily_exps[bd]["borrowed_unpaid"] += unpaid_part

        daily_exps[bd]["count"] += 1
        if r.creator_name:
            daily_exps[bd]["users"].add(r.creator_name)

    # Grouped egg movements by business date across the period
    daily_egg_stmt = (
        select(
            EggEvent.business_date,
            func.coalesce(
                func.sum(
                    case(
                        (and_(EggEvent.type == "received", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                        else_=0,
                    )
                ),
                0,
            ).label("received"),
            func.coalesce(
                func.sum(
                    case(
                        (and_(EggEvent.type == "sold", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                        else_=0,
                    )
                ),
                0,
            ).label("sold"),
            func.coalesce(
                func.sum(
                    case(
                        (and_(EggEvent.type == "cracked", EggEvent.exclude_from_stock.is_(False)), EggEvent.eggs),
                        else_=0,
                    )
                ),
                0,
            ).label("cracked"),
        )
        .where(
            EggEvent.business_date >= start_date,
            EggEvent.business_date <= end_date,
            EggEvent.voided.is_(False),
        )
        .group_by(EggEvent.business_date)
    )
    daily_egg_map = {row.business_date: row for row in db.execute(daily_egg_stmt).all()}

    closings_map = {
        c.business_date: c
        for c in db.scalars(
            select(DailyClosing).where(
                DailyClosing.business_date >= start_date,
                DailyClosing.business_date <= end_date,
                or_(DailyClosing.locked.is_(True), DailyClosing.has_manual_adjustments.is_(True)),
            )
        ).all()
    }

    num_days = (end_date - start_date).days
    if num_days <= 60:
        dates_list = [start_date + timedelta(days=i) for i in range(num_days + 1)]
    else:
        active_dates = set(daily_sales.keys()) | set(daily_exps.keys()) | set(closings_map.keys()) | set(daily_egg_map.keys())
        last_7 = {end_date - timedelta(days=i) for i in range(min(7, num_days + 1))}
        dates_list = sorted(list(active_dates | last_7))

    daily_financial_items = []
    daily_egg_stock_items = []
    if dates_list:
        first_date = dates_list[0]
        running_cash = beginning_money + calculate_all_time_net_cash_flow(db, up_to_date=first_date - timedelta(days=1))
        prev_date = first_date - timedelta(days=1)

        for cur_date in dates_list:
            if (cur_date - prev_date).days > 1:
                running_cash = beginning_money + calculate_all_time_net_cash_flow(db, up_to_date=cur_date - timedelta(days=1))

            opening_cash = running_cash

            s_info = daily_sales.get(cur_date, {"cash": Decimal("0.00"), "borrowed": Decimal("0.00"), "count": 0, "users": set()})
            e_info = daily_exps.get(
                cur_date,
                {
                    "feed": Decimal("0.00"),
                    "feed_paid": Decimal("0.00"),
                    "feed_borrowed": Decimal("0.00"),
                    "crates": Decimal("0.00"),
                    "crates_paid": Decimal("0.00"),
                    "crates_borrowed": Decimal("0.00"),
                    "other": Decimal("0.00"),
                    "other_paid": Decimal("0.00"),
                    "other_borrowed": Decimal("0.00"),
                    "cash_spent": Decimal("0.00"),
                    "borrowed_paid": Decimal("0.00"),
                    "borrowed_unpaid": Decimal("0.00"),
                    "count": 0,
                    "users": set(),
                },
            )
            closing_rec = closings_map.get(cur_date)

            day_cash_rev = (
                Decimal(str(closing_rec.actual_revenue))
                if (closing_rec and closing_rec.locked and closing_rec.actual_revenue is not None)
                else s_info["cash"]
            )
            day_borrowed = s_info["borrowed"]
            day_total_sales = day_cash_rev + day_borrowed

            day_feed = e_info["feed"]
            day_crates = e_info["crates"]
            day_other = e_info["other"]
            day_borrowed_exp_paid = e_info["borrowed_paid"]
            day_borrowed_exp_unpaid = e_info["borrowed_unpaid"]
            day_cash_spent = (
                Decimal(str(closing_rec.actual_expenses))
                if (closing_rec and closing_rec.actual_expenses is not None)
                else e_info["cash_spent"]
            )
            day_total_exp = (
                Decimal(str(closing_rec.actual_expenses))
                if (closing_rec and closing_rec.actual_expenses is not None)
                else (day_feed + day_crates + day_other)
            )

            day_net_flow = day_cash_rev - day_cash_spent
            closing_cash = opening_cash + day_net_flow
            running_cash = closing_cash
            prev_date = cur_date

            logged_users = sorted(list(s_info["users"] | e_info["users"]))
            day_name = cur_date.strftime("%A")

            daily_financial_items.append({
                "date": cur_date,
                "day_name": day_name,
                "opening_money": opening_cash,
                "cash_revenue": day_cash_rev,
                "borrowed_amount": day_borrowed,
                "total_sales_value": day_total_sales,
                "feed_expenses": day_feed,
                "crates_expenses": day_crates,
                "other_expenses": day_other,
                "feed_paid": e_info["feed_paid"],
                "feed_borrowed": e_info["feed_borrowed"],
                "crates_paid": e_info["crates_paid"],
                "crates_borrowed": e_info["crates_borrowed"],
                "other_paid": e_info["other_paid"],
                "other_borrowed": e_info["other_borrowed"],
                "cash_spent": day_cash_spent,
                "borrowed_expenses_paid": day_borrowed_exp_paid,
                "borrowed_expenses_unpaid": day_borrowed_exp_unpaid,
                "total_expenses": day_total_exp,
                "net_cash_flow": day_net_flow,
                "closing_money": closing_cash,
                "logged_by": logged_users,
                "sales_count": s_info["count"],
                "expenses_count": e_info["count"],
            })

            # Daily egg stock flow
            day_egg_row = daily_egg_map.get(cur_date)
            day_received = (
                int(closing_rec.actual_received_eggs)
                if (closing_rec and closing_rec.actual_received_eggs is not None)
                else (int(day_egg_row.received) if day_egg_row else 0)
            )
            day_sold = (
                int(closing_rec.actual_sold_eggs)
                if (closing_rec and closing_rec.actual_sold_eggs is not None)
                else (int(day_egg_row.sold) if day_egg_row else 0)
            )
            day_cracked = int(day_egg_row.cracked) if day_egg_row else 0
            day_opening_eggs = calculate_opening_stock(db, cur_date)
            day_closing_eggs = calculate_closing_stock(db, cur_date)
            day_adjustment = day_closing_eggs - (day_opening_eggs + day_received - day_sold)
            is_locked = bool(closing_rec and closing_rec.locked)

            daily_egg_stock_items.append({
                "date": cur_date,
                "day_name": day_name,
                "opening_eggs": day_opening_eggs,
                "received_eggs": day_received,
                "sold_eggs": day_sold,
                "cracked_eggs": day_cracked,
                "adjustment_eggs": day_adjustment,
                "closing_eggs": day_closing_eggs,
                "locked": is_locked,
            })

    return {
        "period": period_name,
        "start_date": start_date,
        "end_date": end_date,
        "opening_eggs": opening_eggs,
        "gotten_eggs": gotten_eggs,
        "cracked_eggs": cracked_eggs,
        "sold_eggs": sold_eggs,
        "closing_eggs": closing_eggs,
        "stock_adjustment_eggs": stock_adjustment_eggs,
        "daily_egg_stock": daily_egg_stock_items,
        "beginning_money": beginning_money,
        "cash_revenue": cash_revenue,
        "borrowed_unpaid_amount": borrowed_unpaid_amount,
        "borrowed_paid_amount": borrowed_paid_amount,
        "total_sales_amount": total_sales_amount,
        "unpaid_borrowed_all_time": unpaid_borrowed_all_time,
        "unpaid_borrowed_outside_period": unpaid_borrowed_outside_period,
        "feed_expenses": feed_expenses,
        "crates_expenses": crates_expenses,
        "other_expenses": other_expenses,
        "feed_paid": feed_paid,
        "feed_borrowed": feed_borrowed,
        "crates_paid": crates_paid,
        "crates_borrowed": crates_borrowed,
        "other_paid": other_paid,
        "other_borrowed": other_borrowed,
        "cash_spent": cash_spent,
        "borrowed_expenses_paid": borrowed_expenses_paid,
        "borrowed_expenses_unpaid": borrowed_expenses_unpaid,
        "unpaid_borrowed_expenses_all_time": unpaid_borrowed_expenses_all_time,
        "total_expenses": total_expenses,
        "money_left_present": money_left_present,
        "money_left_with_borrowed": money_left_with_borrowed,
        "borrowed_sales": borrowed_sales,
        "borrowed_expenses": borrowed_expenses,
        "daily_financials": daily_financial_items,
        "expenses": expense_items,
        "financial_transactions": tx_items,
    }


def assert_stock_non_negative(
    db: Session,
    target_date: date,
    proposed_egg_delta: int,
) -> None:
    """Ensures that introducing proposed_egg_delta on target_date does not cause stock to fall below zero.

    proposed_egg_delta is negative for egg deductions (e.g. -eggs when selling or cracking).
    """
    if proposed_egg_delta >= 0:
        return

    # Check closing stock of target_date
    book = calculate_daily_book(db, target_date)
    projected_closing = book["closing"] + proposed_egg_delta
    if projected_closing < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"detail": f"Stock cannot be negative (current available: {book['closing']} eggs)", "code": "STOCK_NEGATIVE"},
        )

