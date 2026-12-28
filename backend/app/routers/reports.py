"""Reports router: daily totals over a range, and their CSV export."""

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.permissions import REPORTS_READ
from app.routers.expenses import category_names
from app.schemas import ReportRow
from app.security import get_business_date, require_permission
from app.services.book import calculate_period_summary
from app.services.csv_export import csv_response

router = APIRouter(prefix="/reports", tags=["reports"])


def _report_rows(db: Session, from_date: Optional[date], to_date: Optional[date]) -> List[ReportRow]:
    end = to_date or get_business_date()
    start = from_date or date(2000, 1, 1)
    if start > end:
        raise HTTPException(status_code=400, detail="Start date cannot be after end date")
    summary = calculate_period_summary(db, start, end)
    return [
        ReportRow(
            business_date=eggs["date"],
            opening=eggs["opening_eggs"],
            gotten=eggs["received_eggs"],
            cracked=eggs["cracked_eggs"],
            sold=eggs["sold_eggs"],
            closing=eggs["closing_eggs"],
            revenue=money["cash_revenue"],
            borrowed_amount=money["borrowed_amount"],
            feed=money["feed_expenses"],
            other=money["other_expenses"],
            expenses_by_category=money["expenses_by_category"],
            total_expenses=money["total_expenses"],
            net_margin=money["cash_revenue"] - money["cash_spent"],
            projected_net_margin=money["total_sales_value"] - money["total_expenses"],
            logged_by=money["logged_by"],
            reconciled=eggs["reconciled"],
        )
        for eggs, money in zip(summary["daily_egg_stock"], summary["daily_financials"])
    ]


@router.get("", response_model=List[ReportRow])
def get_reports(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    current_user: User = Depends(require_permission(REPORTS_READ)),
    db: Session = Depends(get_db),
):
    """Daily totals, oldest first; without dates, everything. Ranges over 60 days skip days with no records."""
    return _report_rows(db, from_date, to_date)


@router.get("/export")
def export_reports_csv(
    from_date: Optional[date] = Query(None, alias="from"),
    to_date: Optional[date] = Query(None, alias="to"),
    current_user: User = Depends(require_permission(REPORTS_READ)),
    db: Session = Depends(get_db),
):
    """The same daily totals with one column for every expense category used in the range."""
    report = _report_rows(db, from_date, to_date)
    names = category_names(db)
    used = sorted({slug for r in report for slug in r.expenses_by_category}, key=lambda x: names.get(x, x))
    rows = [[
        "Business Date", "Opening Eggs", "Eggs Added", "Cracked Eggs", "Sold Eggs", "Closing Eggs", "Sales Paid",
        *(f"{names.get(slug, slug)} Expenses" for slug in used),
        "Corrections", "Total Expenses", "Net", "Recorded By",
    ]]
    for r in report:
        by_category = r.expenses_by_category
        rows.append([
            r.business_date, r.opening, r.gotten, r.cracked, r.sold, r.closing, f"{r.revenue:.2f}",
            *(f"{by_category.get(slug, 0):.2f}" for slug in used),
            f"{r.total_expenses - sum(by_category.values()):.2f}",
            f"{r.total_expenses:.2f}", f"{r.net_margin:.2f}", ", ".join(r.logged_by),
        ])
    return csv_response(rows, "daily_totals.csv")
