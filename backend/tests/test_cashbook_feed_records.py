"""Cash book, feed, expense categories, debts, records, and the speed of the balances."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event as sa_event

from app.config import DEFAULT_SECRET_KEY, Settings
from app.models import DailyClosing, DebtPayment, EggEvent, Expense
from app.security import get_business_date, get_user_permissions
from tests.conftest import engine

TODAY = get_business_date()
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def api(client, admin_headers):
    def call(verb, url, expect=200, headers=None, **body):
        res = client.request(verb, url, json=body or None, headers=headers or admin_headers)
        assert res.status_code == expect, res.text
        return res.json() if "json" in res.headers["content-type"] else res.text

    call("PATCH", "/settings", beginning_eggs=3000, beginning_money=1000)
    return call


def balances(api):
    b = api("GET", "/cashbook/balances")
    assert float(b["total"]) == float(b["physical"]) + float(b["ecash"])
    return float(b["physical"]), float(b["ecash"])


# --- Cash book ---

def test_money_goes_to_the_chosen_place_and_transfers_keep_the_total(api):
    assert balances(api) == (1000, 0)
    api("POST", "/events", 201, type="sold", eggs=30, amount=50, payment_method="ecash")
    api("POST", "/events", 201, type="sold", eggs=30, amount=70)
    api("POST", "/expenses", 201, category="other", name="Transport", amount=20, payment_method="ecash")
    assert balances(api) == (1070, 30)

    api("POST", "/cashbook/movements", 201, kind="transfer", method="physical", amount=500)
    assert balances(api) == (570, 530)
    api("POST", "/cashbook/movements", 201, kind="owner_out", method="physical", amount=70, note="School fees")
    assert balances(api) == (500, 530)

    book = api("GET", "/cashbook")
    assert float(book["money_in"]) == 120  # the transfer is neither income nor spending
    assert float(book["money_out"]) == 90
    assert float(book["closing"]) == float(book["lines"][0]["balance"]) == 1030
    only_ecash = api("GET", "/cashbook?method=ecash")
    assert float(only_ecash["money_in"]) == 550
    assert float(only_ecash["closing"]) == 530

    withdrawal = next(x for x in book["lines"] if x["kind"] == "owner_out")
    api("POST", f"/cashbook/movements/{withdrawal['ref_id']}/void")
    assert balances(api) == (570, 530)


def test_part_payments_count_on_the_day_paid(api):
    old = str(TODAY - timedelta(days=40))
    sale = api("POST", "/events", 201, type="sold", eggs=60, amount=300, is_borrowed=True, business_date=old)
    assert balances(api) == (1000, 0)
    api("POST", f"/events/{sale['id']}/pay", amount=100, payment_method="ecash", payment_date=str(YESTERDAY))
    api("POST", f"/events/{sale['id']}/pay")
    assert balances(api) == (1200, 100)

    day_of_sale = api("GET", f"/summary/period?period=day&date={old}")
    assert float(day_of_sale["money_left_present"]) == 1000
    lines = api("GET", f"/cashbook?from={YESTERDAY}")["lines"]
    assert [(x["date"], float(x["amount"]), x["method"]) for x in lines] == [
        (str(TODAY), 200, "physical"),
        (str(YESTERDAY), 100, "ecash"),
    ]
    api("POST", f"/events/{sale['id']}/pay", 400)  # nothing left to pay
    api("POST", f"/events/{sale['id']}/unpay")
    assert balances(api) == (1000, 0)


def test_money_lent_cancelled_records_and_future_dates(api):
    loan = api("POST", "/events", 201, type="sold", eggs=0, amount=250, is_borrowed=True, note="Yaw")
    assert balances(api) == (750, 0)
    api("POST", f"/events/{loan['id']}/pay", amount=100, payment_method="ecash")
    assert balances(api) == (750, 100)
    tomorrow = str(TODAY + timedelta(days=1))
    api("POST", f"/events/{loan['id']}/pay", 400, amount=10, payment_date=tomorrow)
    api("POST", "/cashbook/movements", 400, kind="owner_in", method="ecash", amount=5, business_date=tomorrow)
    api("POST", f"/events/{loan['id']}/void")
    assert balances(api) == (1000, 0)


def test_old_payments_without_a_record_keep_the_total(api, db_session, admin_user):
    """Rows from before payments were logged: paid with no record, and records above what was paid."""
    db_session.add_all(
        [
            EggEvent(user_id=admin_user.id, type="sold", eggs=30, amount=80, is_borrowed=True, paid=True, business_date=YESTERDAY),
            Expense(category="feed", name="F", amount=50, amount_paid=20, is_borrowed=True, paid=False,
                    business_date=YESTERDAY, created_by=admin_user.id,
                    payments=[DebtPayment(amount=35, payment_date=TODAY)]),
        ]
    )
    db_session.commit()
    assert balances(api) == (1060, 0)
    assert float(api("GET", "/cashbook")["closing"]) == 1060


def test_closing_records_over_and_short_and_unlocking_reverses_it(api, client, admin_headers):
    api("POST", "/cashbook/movements", 201, kind="transfer", method="physical", amount=300)
    closed = api("POST", f"/closings/{TODAY}", counted_eggs=3000, counted_physical=690, counted_ecash=305)
    assert float(closed["expected_physical"]) == 700
    assert float(closed["expected_ecash"]) == 300
    assert balances(api) == (690, 305)
    api("POST", "/cashbook/movements", 409, kind="owner_in", method="physical", amount=5)

    # Counting again replaces the first count
    api("POST", f"/closings/{TODAY}", counted_eggs=3000, counted_physical=695, counted_ecash=300)
    assert balances(api) == (695, 300)
    api("POST", f"/closings/{TODAY}/unlock")
    assert balances(api) == (700, 300)

    api("POST", "/cashbook/count", physical=650, ecash=300)
    assert balances(api) == (650, 300)
    corrections = [x for x in api("GET", "/cashbook")["lines"] if x["kind"] == "correction"]
    assert [float(x["amount"]) for x in corrections] == [-50]


def test_reconciled_days_and_the_evening_reminder(api, staff_headers, monkeypatch):
    def at(hour):
        now = datetime(TODAY.year, TODAY.month, TODAY.day, hour, tzinfo=timezone.utc)
        monkeypatch.setattr("app.routers.closings.business_now", lambda: now)

    def days(**kw):
        return api("GET", "/closings", **kw)

    today, yesterday = str(TODAY), str(YESTERDAY)
    count = {"counted_eggs": 3000, "counted_physical": 1000, "counted_ecash": 0}
    at(19)
    assert days() == {"reconciled": [], "due": []}
    at(20)
    assert days()["due"] == [today]
    assert days(headers=staff_headers)["due"] == []  # only people who can reconcile are reminded

    api("POST", "/events", 201, type="received", eggs=30, business_date=yesterday)
    at(8)
    assert days()["due"] == [yesterday]  # missed last night
    api("POST", f"/closings/{yesterday}", **count)
    at(20)
    api("POST", f"/closings/{today}", **count)
    assert days() == {"reconciled": [today, yesterday], "due": []}
    assert days(headers=staff_headers)["reconciled"] == [today, yesterday]  # staff see the mark too

    api("POST", f"/closings/{today}/unlock")
    assert days() == {"reconciled": [yesterday], "due": [today]}


def test_payments_on_a_closed_day_cannot_be_removed(api):
    sale = api("POST", "/events", 201, type="sold", eggs=30, amount=60, is_borrowed=True)
    api("POST", f"/events/{sale['id']}/pay", amount=10, payment_date=str(YESTERDAY))
    api("POST", f"/closings/{YESTERDAY}", counted_eggs=3000)
    api("POST", f"/events/{sale['id']}/unpay", 409)
    api("POST", f"/events/{sale['id']}/void", 409)


def test_old_day_overrides_stay_as_visible_lines(api):
    api("POST", "/expenses", 201, category="feed", amount=20, business_date=str(YESTERDAY))
    api("PUT", f"/closings/{YESTERDAY}/adjustments", actual_expenses=35)
    assert balances(api) == (965, 0)
    line = next(x for x in api("GET", "/cashbook")["lines"] if x["kind"] == "day_correction")
    assert float(line["amount"]) == -15
    # Closing the day without mentioning the override keeps it
    assert float(api("POST", f"/closings/{YESTERDAY}", counted_eggs=3000)["actual_expenses"]) == 35


# --- Feed ---

def test_feed_bags_and_kilograms(api):
    api("PATCH", "/settings", target_present_feed_kg=500)
    assert float(api("POST", "/feed/usage", 201, kg=20)["stock_kg"]) == 480
    api("POST", "/expenses", 201, category="feed", name="Layer mash", amount=900, feed_kg=250, is_borrowed=True)
    feed = api("GET", "/feed")
    assert (float(feed["stock_kg"]), float(feed["given_today_kg"])) == (730, 20)
    assert float(api("GET", f"/expenses?category=feed&from={TODAY}&to={TODAY}")["total"]) == 900
    assert float(api("GET", f"/expenses?category=feed&to={YESTERDAY}")["total"]) == 0
    assert balances(api) == (1000, 0)  # bought on credit

    creditor = api("GET", "/debts")["creditors"][0]
    api("POST", f"/expenses/{creditor['id']}/pay", payment_method="physical")
    assert balances(api) == (100, 0)  # money leaves once
    assert float(api("GET", "/feed")["stock_kg"]) == 730

    api("POST", "/feed/usage", 400, kg=731)
    api("POST", "/feed/usage", 201, kg=600)
    api("POST", f"/expenses/{creditor['id']}/void", 400)  # that feed has already been given
    api("PATCH", f"/expenses/{creditor['id']}", 400, feed_kg=50)
    given = api("GET", "/records?kind=feed")["items"][0]
    api("POST", f"/feed/usage/{given['id']}/void")
    api("POST", f"/expenses/{creditor['id']}/void")
    assert float(api("GET", "/feed")["stock_kg"]) == 480


def test_workers_give_feed_but_never_see_money(api, staff_headers):
    api("PATCH", "/settings", target_present_feed_kg=100)
    status = api("POST", "/feed/usage", 201, headers=staff_headers, kg=10)
    assert "spent" not in status
    assert api("GET", "/settings", headers=staff_headers)["beginning_money"] is None
    api("POST", "/expenses", 403, headers=staff_headers, category="feed", amount=10, feed_kg=50)
    for url in ("/cashbook", "/cashbook/balances", "/cashbook/export", "/debts", "/expenses", "/expenses/export"):
        api("GET", url, 403, headers=staff_headers)


# --- Expenses and categories ---

def test_staff_home_totals_are_their_own_and_hide_feed_cost(api, staff_headers, staff_user, db_session):
    mine = {"headers": staff_headers}
    api("POST", "/events", 201, type="sold", eggs=60, amount=100, **mine)
    api("POST", "/events", 201, type="sold", eggs=30, amount=50, is_borrowed=True, note="Ama", **mine)
    api("POST", "/events", 201, type="received", eggs=90, **mine)
    api("POST", "/events", 201, type="cracked", eggs=3, **mine)
    api("POST", "/expenses", 201, category="other", name="Transport", amount=20, **mine)
    api("POST", "/events", 201, type="sold", eggs=300, amount=999)  # the admin's own sale
    # Workers could record feed purchases in earlier versions
    old = {"amount": 900, "business_date": YESTERDAY, "created_by": staff_user.id, "paid": True}
    db_session.add(Expense(category="feed", name="Layer mash", **old))
    db_session.add(Expense(category="borrowed", name="Old feed", **old))
    db_session.commit()

    totals = {k: float(v) for k, v in api("GET", "/records/totals", **mine).items()}
    assert totals == {
        "sales_count": 2, "sales_paid": 100, "sales_unpaid": 50, "eggs_sold": 90, "eggs_added": 90,
        "eggs_cracked": 3, "expenses_paid": 20, "expenses_unpaid": 0, "feed_given_kg": 0,
    }
    listed = api("GET", "/records", **mine)
    assert listed["count"] == 5
    assert "900" not in str(listed) and "mash" not in str(listed)
    assert float(api("GET", f"/records/totals?to={YESTERDAY}", **mine)["expenses_paid"]) == 0
    assert float(api("GET", "/records/totals")["expenses_paid"]) == 1820  # the admin sees all of it


def test_own_category_reaches_every_total(api, staff_headers):
    category = api("POST", "/expense-categories", 201, name="  Animal  Medicine ")
    assert category["slug"] == "animal-medicine"
    api("POST", "/expense-categories", 409, name="animal medicine")
    api("POST", "/expense-categories", 403, headers=staff_headers, name="Mine")
    api("POST", "/expenses", 422, category="animal-medicine", amount=5)  # must say what it was for
    api("POST", "/expenses", 400, category="unknown", name="x", amount=5)
    api("POST", "/expenses", 201, headers=staff_headers, category="animal-medicine", name="Vaccine", amount=60)
    api("POST", "/expenses", 201, category="crates", amount=40)

    book = api("GET", "/summary")
    assert float(book["total_expenses"]) == 100
    assert float(book["expenses_by_category"]["animal-medicine"]) == 60
    assert float(api("GET", "/summary/period?period=month")["total_expenses"]) == 100
    header, *_, last = api("GET", "/reports/export").strip().splitlines()
    row = dict(zip(header.split(","), last.split(",")))
    assert (row["Animal Medicine Expenses"], row["Crates Expenses"], row["Total Expenses"]) == ("60.00", "40.00", "100.00")

    api("PATCH", "/expense-categories/animal-medicine", is_active=False)
    api("POST", "/expenses", 400, category="animal-medicine", name="More", amount=5)
    assert float(api("GET", "/expenses?category=animal-medicine")["total"]) == 60
    assert api("POST", "/expense-categories", 201, name="Animal medicine")["is_active"] is True


def test_expense_dates_status_and_paging(api):
    for back, amount, credit in ((0, 10, False), (1, 20, True), (2, 40, False), (400, 80, False)):
        api("POST", "/expenses", 201, category="other", name="=Item", amount=amount, is_borrowed=credit,
            business_date=str(TODAY - timedelta(days=back)))

    def total(query):
        return float(api("GET", f"/expenses?{query}")["total"])

    assert total("") == 150  # nothing hidden without a date
    assert total(f"from={YESTERDAY}&to={YESTERDAY}") == 20
    assert total(f"from={TODAY - timedelta(days=2)}&to={YESTERDAY}") == 60
    assert total("status=unpaid") == 20
    page = api("GET", "/expenses?limit=2&offset=2")
    assert [float(e["amount"]) for e in page["items"]] == [40, 80]
    assert (page["count"], float(page["paid"]), float(page["unpaid"])) == (4, 130, 20)
    csv_text = api("GET", "/expenses/export?status=unpaid")
    assert len(csv_text.strip().splitlines()) == 2
    assert "'=Item" in csv_text  # opened in a spreadsheet, this must stay text


# --- Debts and records ---

def test_old_unpaid_debts_show_without_a_date(api):
    old = str(TODAY - timedelta(days=700))
    api("POST", "/events", 201, type="sold", eggs=30, amount=90, is_borrowed=True, business_date=old, note="Ama")
    api("POST", "/expenses", 201, category="feed", amount=70, is_borrowed=True, business_date=old)
    debts = api("GET", "/debts")
    assert (debts["debtors"][0]["note"], float(debts["debtors_owed"])) == ("Ama", 90)
    assert float(debts["creditors_owed"]) == 70
    assert api("GET", "/debts?status=paid")["debtors"] == []


def test_records_are_newest_first_filtered_and_scoped(api, staff_headers):
    api("PATCH", "/settings", target_present_feed_kg=100)
    api("POST", "/events", 201, type="received", eggs=30, note="100% good", business_date=str(YESTERDAY))
    api("POST", "/expenses", 201, category="other", name="Admin secret", amount=9)
    api("POST", "/feed/usage", 201, kg=5)
    api("POST", "/events", 201, headers=staff_headers, type="sold", eggs=30, amount=50, note="Staff sale")
    api("POST", "/expenses", 201, headers=staff_headers, category="other", name="Fuel", amount=7)

    everything = api("GET", "/records")
    assert everything["count"] == 5
    assert everything["items"][-1]["details"] == "100% good"
    assert api("GET", "/records?q=100%25")["count"] == 1
    assert api("GET", f"/records?from={TODAY}&kind=expense")["count"] == 2
    assert api("GET", "/records?limit=2&offset=4")["items"][0]["kind"] == "received"
    assert api("GET", "/records?mine=true")["count"] == 3

    own = api("GET", "/records", headers=staff_headers)["items"]
    assert {r["details"] for r in own} == {"Staff sale", "Fuel"}


# --- Security ---

def test_only_an_admin_can_choose_the_date(api, client):
    """Even a worker with every permission enters records for today only."""
    api("POST", "/users", 201, name="Lead", username="lead", password="leadpass", role="staff",
        permissions=["events:create", "events:edit_all", "events:read_all", "expenses:create", "expenses:edit",
                     "expenses:read", "feed:give", "closings:manage"])
    token = client.post("/auth/login", json={"username": "lead", "password": "leadpass"}).json()["access_token"]
    lead = {"headers": {"Authorization": f"Bearer {token}"}}
    old = str(YESTERDAY)
    api("PATCH", "/settings", target_present_feed_kg=100)

    made = api("POST", "/events", 201, type="received", eggs=30, business_date=old, **lead)
    assert made["business_date"] == str(TODAY)
    sale = api("POST", "/events", 201, type="sold", eggs=30, amount=60, is_borrowed=True, business_date=old, **lead)
    paid = api("POST", f"/events/{sale['id']}/pay", amount=10, payment_date=old, **lead)
    assert [p["payment_date"] for p in paid["payments"]] == [str(TODAY)]
    api("POST", "/expenses", 201, category="other", name="Fuel", amount=5, business_date=old, **lead)
    api("POST", "/feed/usage", 201, kg=5, business_date=old, **lead)
    api("POST", "/cashbook/movements", 201, kind="owner_in", method="physical", amount=5, business_date=old, **lead)
    assert api("GET", f"/records?to={old}")["count"] == 0
    assert api("GET", f"/cashbook?to={old}")["lines"] == []
    assert api("GET", f"/records?from={TODAY}")["count"] == 4
    api("POST", f"/closings/{old}", 403, counted_eggs=1, **lead)

    assert api("POST", "/events", 201, type="received", eggs=30, business_date=old)["business_date"] == old
    api("POST", "/events", 400, type="received", eggs=30, business_date=str(TODAY + timedelta(days=1)))
    api("POST", f"/closings/{old}", counted_eggs=1)


def test_default_secret_key_is_refused_outside_this_machine():
    local = Settings(_env_file=None, DATABASE_URL="postgresql://u:p@localhost/x", SECRET_KEY=DEFAULT_SECRET_KEY)
    local.validate_secret_key()
    live = Settings(_env_file=None, DATABASE_URL="postgresql://u:p@db.example.com/x", SECRET_KEY=DEFAULT_SECRET_KEY)
    with pytest.raises(ValueError):
        live.validate_secret_key()
    assert Settings(_env_file=None).SEED_ADMIN_PASSWORD == ""


def test_default_staff_can_give_feed(staff_user):
    assert "feed:give" in get_user_permissions(staff_user)


# --- Speed ---

def test_query_count_does_not_grow_with_history(api, client, admin_headers, admin_user, db_session):
    def add_days(first, last):
        for back in range(first, last):
            day = TODAY - timedelta(days=back)
            db_session.add_all(
                [
                    EggEvent(user_id=admin_user.id, type="sold", eggs=3, amount=5, amount_paid=5, business_date=day),
                    EggEvent(user_id=admin_user.id, type="sold", eggs=3, amount=5, is_borrowed=True, paid=False, business_date=day),
                    Expense(category="feed", name="F", amount=2, is_borrowed=True, paid=False, business_date=day, created_by=admin_user.id),
                    DailyClosing(business_date=day, locked=True, counted_eggs=100, actual_revenue=6, actual_expenses=1, actual_sold_eggs=4),
                ]
            )
        db_session.commit()

    urls = ["/summary/period?period=all", "/summary/period?period=week", "/summary", "/debts", "/cashbook",
            "/cashbook/balances", "/expenses", "/records", "/reports", "/feed"]

    def queries():
        counts = {}
        for url in urls:
            seen = []

            def listen(*args):
                seen.append(1)

            sa_event.listen(engine, "before_cursor_execute", listen)
            assert client.get(url, headers=admin_headers).status_code == 200
            sa_event.remove(engine, "before_cursor_execute", listen)
            counts[url] = len(seen)
        return counts

    add_days(1, 11)
    few = queries()
    add_days(11, 121)
    assert queries() == few
    assert max(few.values()) <= 30, few
