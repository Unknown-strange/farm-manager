"""Tests for egg events, idempotency, negative stock protection, and daily book math."""

from datetime import date

from app.models import User
from app.security import create_access_token, get_business_date, hash_password


def test_egg_receipt_and_stock_flow(client, staff_headers):
    # 1. Receive 300 eggs
    res = client.post(
        "/events",
        json={"type": "received", "eggs": 300},
        headers=staff_headers,
    )
    assert res.status_code == 201
    event = res.json()
    assert event["eggs"] == 300
    assert event["type"] == "received"


def test_idempotency_key_deduplication(client, staff_headers):
    key = "idem-key-test-123"
    headers = {**staff_headers, "Idempotency-Key": key}

    # First receipt
    res1 = client.post("/events", json={"type": "received", "eggs": 100}, headers=headers)
    assert res1.status_code == 201
    id1 = res1.json()["id"]

    # Duplicate request with same key
    res2 = client.post("/events", json={"type": "received", "eggs": 100}, headers=headers)
    assert res2.status_code == 201 or res2.status_code == 200
    id2 = res2.json()["id"]

    # Must return identical record, not duplicate
    assert id1 == id2


def test_negative_stock_rejection(client, staff_headers):
    # Attempting to sell 500 eggs when there are 0 or fewer available
    res = client.post(
        "/events",
        json={"type": "sold", "eggs": 500, "amount": 600.00},
        headers=staff_headers,
    )
    assert res.status_code == 400
    assert res.json()["code"] == "STOCK_NEGATIVE"


def test_locked_day_rejects_writes(client, staff_headers, admin_headers, db_session):
    from app.security import get_business_date
    today = get_business_date()

    # Admin closes/locks today
    client.post(
        f"/closings/{today}",
        json={"counted_eggs": 0},
        headers=admin_headers,
    )

    # Subsequent event creation on locked day must be rejected with 409
    res = client.post(
        "/events",
        json={"type": "received", "eggs": 50},
        headers=staff_headers,
    )
    assert res.status_code == 409
    assert res.json()["code"] == "DAY_LOCKED"


def test_staff_events_scoping(client, staff_headers, db_session):
    # Create another staff user
    other_staff = User(
        name="Other Staff",
        username="staff2",
        password_hash=hash_password("staffpass"),
        role="staff",
        is_active=True,
    )
    db_session.add(other_staff)
    db_session.commit()
    other_token = create_access_token(user_id=other_staff.id, role="staff")
    other_headers = {"Authorization": f"Bearer {other_token}"}

    # staff1 records receipt
    client.post("/events", json={"type": "received", "eggs": 120}, headers=staff_headers)

    # staff2 records receipt
    client.post("/events", json={"type": "received", "eggs": 80}, headers=other_headers)

    # staff1 lists events -> sees only their own
    res1 = client.get("/events", headers=staff_headers)
    assert res1.status_code == 200
    for ev in res1.json():
        assert ev["user_id"] != other_staff.id


def test_daily_book_math(client, admin_headers):
    from app.security import get_business_date
    today = get_business_date()

    # 1. Receive 1000 eggs
    client.post("/events", json={"type": "received", "eggs": 1000}, headers=admin_headers)

    # 2. Crack 10 eggs
    client.post("/events", json={"type": "cracked", "eggs": 10}, headers=admin_headers)

    # 3. Sell 300 eggs for 450 GHS
    client.post("/events", json={"type": "sold", "eggs": 300, "amount": 450.00}, headers=admin_headers)

    # 4. Expense: 100 GHS feed, 50 GHS other
    client.post("/expenses", json={"category": "feed", "name": "Feed", "amount": 100.00}, headers=admin_headers)
    client.post("/expenses", json={"category": "other", "name": "Bags", "amount": 50.00}, headers=admin_headers)

    # 5. Fetch Daily Book
    res = client.get(f"/summary?date={today}", headers=admin_headers)
    assert res.status_code == 200
    book = res.json()

    assert book["gotten"] == 1000
    assert book["cracked"] == 10
    assert book["sold"] == 300
    assert book["closing"] == 1000 - 300  # 700 (cracked is recorded, not subtracted from closing stock)
    assert float(book["revenue"]) == 450.00
    assert float(book["feed"]) == 100.00
    assert float(book["other"]) == 50.00
    assert float(book["total_expenses"]) == 150.00
    assert float(book["net_margin"]) == 450.00 - 150.00  # 300.00


def test_sale_crates_and_price_auto_multiplication(client, staff_headers):
    # 1. Staff receives stock so stock is available to sell
    client.post("/events", json={"type": "received", "eggs": 500}, headers=staff_headers)

    # 2. Staff records sale providing only crates and price_per_crate (no amount, no eggs)
    res = client.post(
        "/events",
        json={
            "type": "sold",
            "crates": 10,
            "price_per_crate": 45.50,
            "note": "Wholesale customer",
        },
        headers=staff_headers,
    )
    assert res.status_code == 201
    data = res.json()
    # Eggs should default to 10 * 30 = 300 eggs
    assert data["eggs"] == 300
    # Amount should be multiplied: 10 * 45.50 = 455.00
    assert float(data["amount"]) == 455.00
    assert data["note"] == "Wholesale customer"

    # 3. Staff records another sale with crates and price_per_crate
    res2 = client.post(
        "/events",
        json={
            "type": "sold",
            "crates": 4,
            "price_per_crate": 40.00,
        },
        headers=staff_headers,
    )
    assert res2.status_code == 201
    data2 = res2.json()
    assert data2["eggs"] == 120
    assert float(data2["amount"]) == 160.00


def test_sale_missing_amount_and_price_rejected(client, staff_headers):
    # Missing amount AND missing (crates + price_per_crate)
    res = client.post(
        "/events",
        json={"type": "sold", "eggs": 30},
        headers=staff_headers,
    )
    assert res.status_code == 422


def test_single_eggs_borrowed_sale_admin_pay_and_period_summaries(client, staff_headers, admin_headers):
    from app.security import get_business_date
    today = get_business_date()

    # 1. Receive 500 eggs
    client.post("/events", json={"type": "received", "eggs": 500}, headers=staff_headers)

    # 2. Paid sale by crates: 5 crates @ 40.00 = 200.00 (150 eggs)
    r_paid = client.post(
        "/events",
        json={"type": "sold", "crates": 5, "price_per_crate": 40.00, "is_borrowed": False},
        headers=staff_headers,
    )
    assert r_paid.status_code == 201
    assert r_paid.json()["eggs"] == 150
    assert float(r_paid.json()["amount"]) == 200.00
    assert r_paid.json()["is_borrowed"] is False
    assert r_paid.json()["paid"] is True

    # 3. Borrowed (unpaid) sale by single eggs: 25 eggs @ 2.00 each = 50.00
    r_borrowed = client.post(
        "/events",
        json={
            "type": "sold",
            "eggs": 25,
            "price_per_egg": 2.00,
            "is_borrowed": True,
            "note": "Auntie Ama credit",
        },
        headers=staff_headers,
    )
    assert r_borrowed.status_code == 201
    borrowed_data = r_borrowed.json()
    borrowed_id = borrowed_data["id"]
    assert borrowed_data["eggs"] == 25
    assert float(borrowed_data["amount"]) == 50.00
    assert borrowed_data["is_borrowed"] is True
    assert borrowed_data["paid"] is False

    # 4. Record an expense of 80.00
    client.post(
        "/expenses",
        json={"category": "crates", "name": "Crates", "amount": 80.00},
        headers=staff_headers,
    )

    # 5. Check Daily Book & Period Summary (week, month, year) BEFORE borrowed is paid
    for p in ("day", "week", "month", "year"):
        p_res = client.get(f"/summary/period?period={p}&date={today}", headers=admin_headers)
        assert p_res.status_code == 200
        ps = p_res.json()
        assert ps["gotten_eggs"] == 500
        assert ps["sold_eggs"] == 175
        assert ps["closing_eggs"] == 325
        # Present money gained is 200.00, borrowed unpaid is 50.00, total sales is 250.00
        assert float(ps["cash_revenue"]) == 200.00
        assert float(ps["borrowed_unpaid_amount"]) == 50.00
        assert float(ps["total_sales_amount"]) == 250.00
        assert float(ps["total_expenses"]) == 80.00
        # Money left present now = 200 - 80 = 120.00
        assert float(ps["money_left_present"]) == 120.00
        # Money to be had if borrowed is paid = 250 - 80 = 170.00
        assert float(ps["money_left_with_borrowed"]) == 170.00
        assert len(ps["borrowed_sales"]) == 1
        assert ps["borrowed_sales"][0]["id"] == borrowed_id
        assert ps["borrowed_sales"][0]["paid"] is False

    # 6. Staff cannot mark borrowed sale as paid -> 403 FORBIDDEN
    staff_pay = client.post(f"/events/{borrowed_id}/pay", headers=staff_headers)
    assert staff_pay.status_code == 403

    # 7. Admin marks borrowed sale as paid -> 200 OK
    admin_pay = client.post(f"/events/{borrowed_id}/pay", headers=admin_headers)
    assert admin_pay.status_code == 200
    assert admin_pay.json()["paid"] is True
    assert admin_pay.json()["is_borrowed"] is True

    # 8. Verify Period Summary AFTER borrowed sale is paid by Admin
    ps_after = client.get(f"/summary/period?period=week&date={today}", headers=admin_headers).json()
    assert float(ps_after["cash_revenue"]) == 250.00
    assert float(ps_after["borrowed_unpaid_amount"]) == 0.00
    assert float(ps_after["borrowed_paid_amount"]) == 50.00
    assert float(ps_after["money_left_present"]) == 170.00
    assert float(ps_after["money_left_with_borrowed"]) == 170.00


def test_soft_delete_staff_preserves_all_historical_data(client, admin_headers):
    """Verifies that soft-deleting a staff user revokes their access immediately while preserving 100% of their recorded data."""
    today = get_business_date().isoformat()

    # 1. Admin creates a new staff user
    create_res = client.post(
        "/users",
        json={
            "name": "Abena Mensah",
            "username": "abena_staff",
            "password": "secret123",
            "role": "staff",
        },
        headers=admin_headers,
    )
    assert create_res.status_code == 201
    abena = create_res.json()
    abena_id = abena["id"]
    assert abena["is_deleted"] is False
    assert abena["is_active"] is True

    # 2. Abena logs in and records received eggs, a sale, and an expense
    login_res = client.post("/auth/login", json={"username": "abena_staff", "password": "secret123"})
    assert login_res.status_code == 200
    abena_token = login_res.json()["access_token"]
    abena_headers = {"Authorization": f"Bearer {abena_token}"}

    r_rec = client.post("/events", json={"type": "received", "eggs": 120}, headers=abena_headers)
    assert r_rec.status_code == 201

    r_sale = client.post(
        "/events",
        json={"type": "sold", "crates": 2, "price_per_crate": "45.00", "note": "Abena customer"},
        headers=abena_headers,
    )
    assert r_sale.status_code == 201
    sale_id = r_sale.json()["id"]

    r_exp = client.post(
        "/expenses",
        json={"category": "crates", "name": "New crates", "amount": "25.00"},
        headers=abena_headers,
    )
    assert r_exp.status_code == 201
    expense_id = r_exp.json()["id"]

    # 3. Admin soft-deletes Abena's user account
    del_res = client.delete(f"/users/{abena_id}", headers=admin_headers)
    assert del_res.status_code == 200
    deleted_user = del_res.json()
    assert deleted_user["is_deleted"] is True
    assert deleted_user["is_active"] is False
    assert deleted_user["deleted_at"] is not None

    # 4. Abena immediately loses access (both existing token and new login attempts fail)
    me_res = client.get("/auth/me", headers=abena_headers)
    assert me_res.status_code == 401

    relogin_res = client.post("/auth/login", json={"username": "abena_staff", "password": "secret123"})
    assert relogin_res.status_code == 401

    # 5. All of Abena's historical data (events, expenses, summaries, worker breakdown) is preserved!
    events_list = client.get(f"/events?user_id={abena_id}", headers=admin_headers).json()
    assert len(events_list) == 2
    assert all(ev["user_name"] == "Abena Mensah" for ev in events_list)

    expenses_list = client.get(f"/expenses?user_id={abena_id}", headers=admin_headers).json()["items"]
    assert len(expenses_list) == 1
    assert expenses_list[0]["created_by_name"] == "Abena Mensah"
    assert float(expenses_list[0]["amount"]) == 25.00

    daily_book = client.get(f"/summary?date={today}", headers=admin_headers).json()
    assert daily_book["gotten"] >= 120
    assert daily_book["sold"] >= 60
    assert float(daily_book["revenue"]) >= 90.00
    abena_worker_row = next((w for w in daily_book["by_worker"] if w["user_id"] == abena_id), None)
    assert abena_worker_row is not None
    assert abena_worker_row["user_name"] == "Abena Mensah"
    assert abena_worker_row["sold_eggs"] == 60
    assert float(abena_worker_row["sold_amount"]) == 90.00

    # 6. Verify DELETE on events and expenses also performs soft-delete (voided=True) rather than hard delete
    del_ev = client.delete(f"/events/{sale_id}", headers=admin_headers)
    assert del_ev.status_code == 200
    assert del_ev.json()["voided"] is True

    del_exp = client.delete(f"/expenses/{expense_id}", headers=admin_headers)
    assert del_exp.status_code == 200
    assert del_exp.json()["voided"] is True


def test_beginning_entry_balances_and_historical_borrowed_flow(client, admin_headers):
    """Tests setting beginning eggs & manual money, logging old borrowed sales, and toggling paid/unpaid status."""
    today = get_business_date().isoformat()

    # 1. Admin sets beginning eggs (300 eggs = 10 crates) and exact present money (GH₵ 1,500.00)
    patch_res = client.patch(
        "/settings",
        json={"beginning_eggs": 300, "target_present_money": "1500.00"},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["beginning_eggs"] == 300

    # Verify all-time period summary reflects 300 eggs and 1500.00 present money
    ps1 = client.get(f"/summary/period?period=all&date={today}", headers=admin_headers).json()
    assert ps1["closing_eggs"] == 300
    assert float(ps1["money_left_present"]) == 1500.00

    # 2. Admin logs an old borrowed sale (90 eggs, GH₵ 135.00 owed, exclude_from_stock=True)
    old_borrowed = client.post(
        "/events",
        json={
            "type": "sold",
            "eggs": 90,
            "amount": "135.00",
            "is_borrowed": True,
            "exclude_from_stock": True,
            "business_date": "2026-01-15",
            "note": "Old debtor Kwesi",
        },
        headers=admin_headers,
    )
    assert old_borrowed.status_code == 201
    b_id = old_borrowed.json()["id"]
    assert old_borrowed.json()["is_borrowed"] is True
    assert old_borrowed.json()["paid"] is False
    assert old_borrowed.json()["exclude_from_stock"] is True

    # Verify stock is still 300 (since exclude_from_stock=True), present money is 1500.00, and projected money is 1635.00
    ps2 = client.get(f"/summary/period?period=all&date={today}", headers=admin_headers).json()
    assert ps2["closing_eggs"] == 300
    assert float(ps2["money_left_present"]) == 1500.00
    assert float(ps2["borrowed_unpaid_amount"]) == 135.00
    assert float(ps2["money_left_with_borrowed"]) == 1635.00

    # Also verify Summary page: default period=week on today has 0 in-period borrowed, but tracks all-time open debt (135.00)
    ps_week = client.get(f"/summary/period?period=week&date={today}", headers=admin_headers).json()
    assert float(ps_week["money_left_present"]) == 1500.00
    assert float(ps_week["borrowed_unpaid_amount"]) == 0.00
    assert float(ps_week["unpaid_borrowed_all_time"]) == 135.00
    assert float(ps_week["unpaid_borrowed_outside_period"]) == 135.00

    # For the week of 2026-01-15 containing the credit sale, it is reflected in that week's borrowed_unpaid_amount
    ps_jan_week = client.get("/summary/period?period=week&date=2026-01-15", headers=admin_headers).json()
    assert float(ps_jan_week["borrowed_unpaid_amount"]) == 135.00

    # 3. Admin marks the borrowed entry as Paid -> present money increases to 1635.00
    pay_res = client.post(f"/events/{b_id}/pay", headers=admin_headers)
    assert pay_res.status_code == 200
    assert pay_res.json()["paid"] is True

    ps3 = client.get(f"/summary/period?period=all&date={today}", headers=admin_headers).json()
    assert float(ps3["money_left_present"]) == 1635.00
    assert float(ps3["borrowed_unpaid_amount"]) == 0.00

    # 4. Admin can revert status back to Unpaid if needed -> present money returns to 1500.00
    unpay_res = client.post(f"/events/{b_id}/unpay", headers=admin_headers)
    assert unpay_res.status_code == 200
    assert unpay_res.json()["paid"] is False

    ps4 = client.get(f"/summary/period?period=all&date={today}", headers=admin_headers).json()
    assert float(ps4["money_left_present"]) == 1500.00
    assert float(ps4["borrowed_unpaid_amount"]) == 135.00


def test_reconciliation_overrides_carry_forward_and_unlock(client, admin_headers, staff_headers):
    """Tests that locking a day with physical count and actuals overrides daily book,
    anchors subsequent opening stock, adjusts Money We Have, and correctly rolls back on unlock."""
    d1 = "2026-03-01"
    d2 = "2026-03-02"

    # Reset beginning settings
    client.patch(
        "/settings",
        json={"beginning_eggs": 100, "target_present_money": "500.00"},
        headers=admin_headers,
    )

    # Log entries on d1 (using admin_headers to set specific business_date)
    client.post("/events", json={"type": "received", "eggs": 200, "business_date": d1}, headers=admin_headers)
    client.post(
        "/events",
        json={"type": "sold", "eggs": 50, "amount": "75.00", "is_borrowed": False, "business_date": d1},
        headers=admin_headers,
    )
    client.post(
        "/expenses",
        json={"category": "feed", "name": "Feed bag", "amount": "20.00", "business_date": d1},
        headers=admin_headers,
    )

    # Initial book for d1
    b1_before = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_before["opening"] == 100
    assert b1_before["closing"] == 250
    assert float(b1_before["revenue"]) == 75.00
    assert float(b1_before["total_expenses"]) == 20.00
    assert b1_before["locked"] is False
    assert b1_before["reconciled"] is False

    # Day 2 opening before reconciliation
    b2_before = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_before["opening"] == 250

    # Lock d1 with actual overrides: counted 240, actual revenue 100.00, actual expenses 30.00, actual sold 55
    lock_res = client.post(
        f"/closings/{d1}",
        json={
            "counted_eggs": 240,
            "actual_revenue": "100.00",
            "actual_expenses": "30.00",
            "actual_sold_eggs": 55,
        },
        headers=admin_headers,
    )
    assert lock_res.status_code == 200
    closing_data = lock_res.json()
    assert closing_data["locked"] is True
    assert closing_data["counted_eggs"] == 240
    assert float(closing_data["actual_revenue"]) == 100.00
    assert float(closing_data["actual_expenses"]) == 30.00
    assert closing_data["actual_sold_eggs"] == 55
    assert closing_data["difference_eggs"] == -10

    # Verify d1 daily book now reflects actuals and shows reconciled flag
    b1_after = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_after["closing"] == 240
    assert float(b1_after["revenue"]) == 100.00
    assert float(b1_after["total_expenses"]) == 30.00
    assert b1_after["sold"] == 55
    assert b1_after["locked"] is True
    assert b1_after["reconciled"] is True
    assert float(b1_after["recorded_revenue"]) == 75.00
    assert float(b1_after["recorded_expenses"]) == 20.00
    assert b1_after["recorded_sold"] == 50
    assert b1_after["computed_closing"] == 250

    # Verify d2 opening is now anchored at 240
    b2_after = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_after["opening"] == 240

    # Verify all-time Money We Have (Present) reflects overrides:
    # 500 (beginning) + 100 (actual rev) - 30 (actual exp) = 570.00
    ps_all = client.get(f"/summary/period?period=all&date={d2}", headers=admin_headers).json()
    assert float(ps_all["money_left_present"]) == 570.00
    assert ps_all["closing_eggs"] == 240

    # Unlock d1
    unlock_res = client.post(f"/closings/{d1}/unlock", headers=admin_headers)
    assert unlock_res.status_code == 200
    assert unlock_res.json()["locked"] is False

    # Verify d1 reverts to recorded values
    b1_unlocked = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_unlocked["locked"] is False
    assert b1_unlocked["reconciled"] is False
    assert b1_unlocked["closing"] == 250
    assert float(b1_unlocked["revenue"]) == 75.00
    assert float(b1_unlocked["total_expenses"]) == 20.00

    # Verify d2 opening stock reverts to 250
    b2_unlocked = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_unlocked["opening"] == 250

    # Verify Money We Have reverts: 500 + 75 - 20 = 555.00
    ps_all_unlocked = client.get(f"/summary/period?period=all&date={d2}", headers=admin_headers).json()
    assert float(ps_all_unlocked["money_left_present"]) == 555.00


def test_previous_day_32_crates_today_16_received_5_sold_equals_43_crates(client, admin_headers, staff_headers):
    """Verifies that 32 crates opening + 16 crates received - 5 crates sold = 43 crates remaining."""
    from datetime import timedelta
    d1 = date(2026, 7, 1)
    d2 = d1 + timedelta(days=1)

    # Day 1: locked storeroom count of 32 crates (32 * 30 = 960 eggs)
    lock_res = client.post(
        f"/closings/{d1}",
        json={"counted_eggs": 960},
        headers=admin_headers,
    )
    assert lock_res.status_code == 200

    # Day 2: receive 16 crates (16 * 30 = 480 eggs)
    rec_res = client.post(
        "/events",
        json={"type": "received", "eggs": 480, "business_date": str(d2)},
        headers=admin_headers,
    )
    assert rec_res.status_code == 201

    # Day 2: sell 5 crates (5 * 30 = 150 eggs)
    sale_res = client.post(
        "/events",
        json={"type": "sold", "eggs": 150, "crates": 5, "price_per_crate": 40.00, "business_date": str(d2)},
        headers=admin_headers,
    )
    assert sale_res.status_code == 201

    # Check Day 2 daily book
    book_res = client.get(f"/summary?date={d2}", headers=admin_headers)
    assert book_res.status_code == 200
    book = book_res.json()

    # Opening must be 960 eggs (32 crates)
    assert book["opening"] == 960
    assert book["opening_anchor_date"] == str(d1)
    assert book["opening_anchor_eggs"] == 960

    # Gotten = 480 (16 crates), Sold = 150 (5 crates)
    assert book["gotten"] == 480
    assert book["sold"] == 150

    # Closing must be 960 + 480 - 150 = 1290 eggs = 43 crates
    assert book["closing"] == 1290
    assert book["closing"] // 30 == 43
    assert book["closing"] % 30 == 0


def test_period_summary_daily_financials_and_named_expenses(client, admin_headers, staff_headers):
    """Verifies that period summary returns day-by-day money breakdown, named expenses, and all financial transactions."""
    d1 = date(2026, 8, 3)  # Monday
    d2 = date(2026, 8, 4)  # Tuesday

    # Set beginning money = 500.00
    patch_res = client.patch(
        "/settings",
        json={"beginning_money": 500.00, "beginning_eggs": 100},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200

    # Monday: Admin records a cash sale of 200.00 on business_date d1
    client.post(
        "/events",
        json={"type": "sold", "eggs": 60, "crates": 2, "price_per_crate": 100.00, "business_date": str(d1)},
        headers=admin_headers,
    )
    # Monday: Admin records a named expense "Transport to market" of 50.00 on business_date d1
    client.post(
        "/expenses",
        json={"category": "other", "name": "Transport to market", "amount": 50.00, "business_date": str(d1)},
        headers=admin_headers,
    )

    # Tuesday: Admin records a feed expense "5 bags layer mash" of 120.00
    client.post(
        "/expenses",
        json={"category": "feed", "name": "5 bags layer mash", "quantity": "5 bags", "amount": 120.00, "business_date": str(d2)},
        headers=admin_headers,
    )

    # Query week summary
    res = client.get(f"/summary/period?period=week&date={d1}", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()

    # Verify daily financials has 7 days (Monday to Sunday)
    assert len(data["daily_financials"]) == 7
    d1_entry = next(d for d in data["daily_financials"] if d["date"] == str(d1))
    assert d1_entry["day_name"] == "Monday"
    assert float(d1_entry["opening_money"]) == 500.00
    assert float(d1_entry["cash_revenue"]) == 200.00
    assert float(d1_entry["other_expenses"]) == 50.00
    assert float(d1_entry["closing_money"]) == 650.00
    assert len(d1_entry["logged_by"]) > 0

    d2_entry = next(d for d in data["daily_financials"] if d["date"] == str(d2))
    assert d2_entry["day_name"] == "Tuesday"
    assert float(d2_entry["opening_money"]) == 650.00
    assert float(d2_entry["feed_expenses"]) == 120.00
    assert float(d2_entry["closing_money"]) == 530.00

    # Verify named expenses list
    assert len(data["expenses"]) == 2
    names = [e["name"] for e in data["expenses"]]
    assert "Transport to market" in names
    assert "5 bags layer mash" in names
    for exp in data["expenses"]:
        assert exp["created_by_name"] != ""

    # Verify all financial transactions list
    assert len(data["financial_transactions"]) == 3


def test_user_scenario_1150_opening_230_sales_22_expense_equals_1358(client, admin_headers):
    """Verifies that 1150 opening + 230 sale - 22 expense = 1358 money in hand, not 1380."""
    d = date(2026, 9, 10)

    # Set beginning baseline money = 1150.00
    patch_res = client.patch(
        "/settings",
        json={"beginning_money": 1150.00},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200

    # Receive eggs first so stock is not negative
    client.post(
        "/events",
        json={"type": "received", "eggs": 300, "business_date": str(d)},
        headers=admin_headers,
    )

    # Record sale of 230.00
    s_res = client.post(
        "/events",
        json={"type": "sold", "eggs": 90, "amount": 230.00, "business_date": str(d)},
        headers=admin_headers,
    )
    assert s_res.status_code == 201

    # Record expense of 22.00
    e_res = client.post(
        "/expenses",
        json={"category": "other", "name": "Disinfectant", "amount": 22.00, "business_date": str(d)},
        headers=admin_headers,
    )
    assert e_res.status_code == 201

    # Check period summary for that date
    sum_res = client.get(f"/summary/period?period=day&date={d}", headers=admin_headers)
    assert sum_res.status_code == 200
    data = sum_res.json()

    assert float(data["cash_revenue"]) == 230.00
    assert float(data["other_expenses"]) == 22.00
    assert float(data["total_expenses"]) == 22.00
    assert float(data["money_left_present"]) == 1358.00

    # Also check daily_financials entry
    day_entry = data["daily_financials"][0]
    assert float(day_entry["opening_money"]) == 1150.00
    assert float(day_entry["cash_revenue"]) == 230.00
    assert float(day_entry["other_expenses"]) == 22.00
    assert float(day_entry["net_cash_flow"]) == 208.00
    assert float(day_entry["closing_money"]) == 1358.00


def test_period_summary_egg_stock_and_reconciliation(client, admin_headers):
    """Verifies that period summary returns full egg stock reconciliation:
    opening + gotten - sold + adjustment = closing (cracked eggs are recorded but not subtracted),
    and returns daily_egg_stock entries for the week."""
    # Week dates (Monday to Sunday)
    mon = "2026-06-01"
    tue = "2026-06-02"
    wed = "2026-06-03"

    # Reset beginning settings
    client.patch("/settings", json={"beginning_eggs": 300, "target_present_money": "1000.00"}, headers=admin_headers)

    # Mon: received 60 eggs (2 crates), sold 30 eggs (1 crate)
    client.post("/events", json={"type": "received", "eggs": 60, "business_date": mon}, headers=admin_headers)
    client.post("/events", json={"type": "sold", "eggs": 30, "amount": "45.00", "is_borrowed": False, "business_date": mon}, headers=admin_headers)

    # Tue: cracked 5 eggs (recorded, does not reduce closing stock)
    client.post("/events", json={"type": "cracked", "eggs": 5, "business_date": tue}, headers=admin_headers)

    # Lock Tue with physical count mismatch: system closing is 300 + 60 - 30 = 330, counted = 325 (-5 adjustment)
    client.post(
        f"/closings/{tue}",
        json={"counted_eggs": 325},
        headers=admin_headers,
    )

    # Wed: received 30 eggs
    client.post("/events", json={"type": "received", "eggs": 30, "business_date": wed}, headers=admin_headers)

    # Fetch week summary
    res = client.get(f"/summary/period?period=week&date={wed}", headers=admin_headers)
    assert res.status_code == 200
    data = res.json()

    assert data["opening_eggs"] == 300
    assert data["gotten_eggs"] == 90  # 60 + 30
    assert data["sold_eggs"] == 30
    assert data["cracked_eggs"] == 5
    assert data["stock_adjustment_eggs"] == -5
    # Closing = 300 + 90 - 30 + (-5) = 355
    assert data["closing_eggs"] == 355
    assert (
        data["opening_eggs"]
        + data["gotten_eggs"]
        - data["sold_eggs"]
        + data["stock_adjustment_eggs"]
        == data["closing_eggs"]
    )

    # Check daily_egg_stock
    assert len(data["daily_egg_stock"]) == 7  # 7 days of the week (Mon-Sun)
    for row in data["daily_egg_stock"]:
        assert (
            row["opening_eggs"]
            + row["received_eggs"]
            - row["sold_eggs"]
            + row["adjustment_eggs"]
            == row["closing_eggs"]
        )

    tue_row = next(r for r in data["daily_egg_stock"] if r["date"] == tue)
    assert tue_row["adjustment_eggs"] == -5
    assert tue_row["locked"] is True


def test_44c15e_opening_plus_17c6e_received_with_22_cracked_equals_61c21e(client, admin_headers):
    """Verifies exact live scenario:
    Opening = 44 crates + 15 eggs (1335 eggs)
    Received = 17 crates + 6 eggs (516 eggs)
    Cracked = 22 eggs (recorded for tracking only, not subtracted)
    Closing Stock = 1335 + 516 = 1851 eggs = 61 crates + 21 eggs (NOT 60 crates + 29 eggs)."""
    d = "2026-10-15"

    # 1. Set beginning stock to 44 crates + 15 eggs = 1335 eggs
    patch_res = client.patch(
        "/settings",
        json={"beginning_eggs": 44 * 30 + 15},
        headers=admin_headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["beginning_eggs"] == 1335

    # 2. Receive 17 crates + 6 eggs = 516 eggs
    rec_res = client.post(
        "/events",
        json={"type": "received", "eggs": 17 * 30 + 6, "business_date": d},
        headers=admin_headers,
    )
    assert rec_res.status_code == 201
    assert rec_res.json()["eggs"] == 516

    # 3. Log 22 cracked eggs
    crack_res = client.post(
        "/events",
        json={"type": "cracked", "eggs": 22, "business_date": d},
        headers=admin_headers,
    )
    assert crack_res.status_code == 201
    assert crack_res.json()["eggs"] == 22

    # 4. Verify Daily Book (/summary)
    book_res = client.get(f"/summary?date={d}", headers=admin_headers)
    assert book_res.status_code == 200
    book = book_res.json()

    assert book["opening"] == 1335
    assert book["gotten"] == 516
    assert book["cracked"] == 22
    assert book["sold"] == 0
    assert book["closing"] == 1851
    assert book["closing"] // 30 == 61
    assert book["closing"] % 30 == 21

    # 5. Verify Period Summary (/summary/period)
    ps_res = client.get(f"/summary/period?period=week&date={d}", headers=admin_headers)
    assert ps_res.status_code == 200
    ps = ps_res.json()

    assert ps["opening_eggs"] == 1335
    assert ps["gotten_eggs"] == 516
    assert ps["cracked_eggs"] == 22
    assert ps["sold_eggs"] == 0
    assert ps["closing_eggs"] == 1851
    assert ps["closing_eggs"] // 30 == 61
    assert ps["closing_eggs"] % 30 == 21


def test_manual_entry_change_opening_day_eggs_and_present_available_eggs(client, admin_headers):
    """Verifies that Admin can change either:
    1. Opening Day Eggs (target_opening_eggs + target_opening_date)
    2. Current Eggs Available in Stock (target_present_eggs)
    even after prior days or events have been recorded."""
    d1 = "2026-11-01"
    d2 = "2026-11-02"

    # Day 1: receive 300 eggs and lock Day 1 with counted_eggs = 300
    client.post(
        "/events",
        json={"type": "received", "eggs": 300, "business_date": d1},
        headers=admin_headers,
    )
    client.post(
        f"/closings/{d1}",
        json={"counted_eggs": 300},
        headers=admin_headers,
    )

    # Day 2 starts at 300 opening, receives 516 eggs (17c + 6e)
    client.post(
        "/events",
        json={"type": "received", "eggs": 516, "business_date": d2},
        headers=admin_headers,
    )

    # 1. Admin changes Day 2's Opening Day Eggs to 1335 (44c + 15e)
    res1 = client.patch(
        "/settings",
        json={"target_opening_eggs": 1335, "target_opening_date": d2},
        headers=admin_headers,
    )
    assert res1.status_code == 200

    book_d2 = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert book_d2["opening"] == 1335
    assert book_d2["gotten"] == 516
    assert book_d2["closing"] == 1851  # 61 crates + 21 eggs

    # 2. Admin changes Current Eggs Available Now (In Stock) on Day 2 to 1500 (50 crates)
    res2 = client.patch(
        "/settings",
        json={"target_present_eggs": 1500, "target_opening_date": d2},
        headers=admin_headers,
    )
    assert res2.status_code == 200

    book_d2_after = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert book_d2_after["closing"] == 1500
    assert book_d2_after["opening"] == 1500 - 516  # 984 opening + 516 received = 1500 available now


def test_crates_and_borrowed_expenses_lifecycle_and_cash_flow(client, admin_headers):
    """Verifies that:
    1. 'crates' expense is recorded and deducted immediately from Money We Have.
    2. 'borrowed' expense is NOT deducted from Money We Have while unpaid (paid=False).
    3. Marking a borrowed expense as paid (POST /expenses/{id}/pay) deducts it from Money We Have.
    4. Reverting it to unpaid (POST /expenses/{id}/unpay) restores Money We Have."""
    d = "2026-11-10"

    # Start with GH₵ 1,000.00 beginning money
    client.patch(
        "/settings",
        json={"beginning_money": 1000.00, "beginning_eggs": 300},
        headers=admin_headers,
    )

    # 1. Record a Crates expense of GH₵ 150.00
    crates_res = client.post(
        "/expenses",
        json={"category": "crates", "quantity": "50 empty crates", "amount": 150.00, "business_date": d},
        headers=admin_headers,
    )
    assert crates_res.status_code == 201

    # 2. Record a Borrowed Expense of GH₵ 400.00 (e.g. Feed on credit)
    borrowed_res = client.post(
        "/expenses",
        json={"category": "borrowed", "name": "Feed on credit", "quantity": "4 bags", "amount": 400.00, "business_date": d},
        headers=admin_headers,
    )
    assert borrowed_res.status_code == 201
    borrowed_id = borrowed_res.json()["id"]

    # 3. Check Daily Book & Period Summary BEFORE marking borrowed expense as paid
    book1 = client.get(f"/summary?date={d}", headers=admin_headers).json()
    assert float(book1["crates"]) == 150.00
    assert float(book1["feed"]) == 400.00  # Feed on credit is now included in feed!
    assert float(book1["cash_spent"]) == 150.00  # Only paid cash deducted
    assert float(book1["borrowed_expenses_unpaid"]) == 400.00
    assert float(book1["borrowed_expenses_paid"]) == 0.00
    assert float(book1["total_expenses"]) == 550.00  # Total expenses incurred (150 + 400)

    ps1 = client.get(f"/summary/period?period=week&date={d}", headers=admin_headers).json()
    assert float(ps1["crates_expenses"]) == 150.00
    assert float(ps1["feed_expenses"]) == 400.00
    assert float(ps1["cash_spent"]) == 150.00
    assert float(ps1["borrowed_expenses_unpaid"]) == 400.00
    assert float(ps1["total_expenses"]) == 550.00
    assert float(ps1["money_left_present"]) == 850.00  # 1000 - 150 = 850 (borrowed 400 NOT subtracted)
    assert len(ps1["borrowed_expenses"]) == 1
    assert ps1["borrowed_expenses"][0]["paid"] is False

    # 4. Admin marks Borrowed Expense as PAID in Summary; money leaves on the day of payment
    pay_res = client.post(f"/expenses/{borrowed_id}/pay", json={"payment_date": d}, headers=admin_headers)
    assert pay_res.status_code == 200
    assert pay_res.json()["paid"] is True

    book2 = client.get(f"/summary?date={d}", headers=admin_headers).json()
    assert float(book2["borrowed_expenses_unpaid"]) == 0.00
    assert float(book2["borrowed_expenses_paid"]) == 400.00
    assert float(book2["total_expenses"]) == 550.00  # 150 + 400 = 550

    ps2 = client.get(f"/summary/period?period=week&date={d}", headers=admin_headers).json()
    assert float(ps2["borrowed_expenses_unpaid"]) == 0.00
    assert float(ps2["borrowed_expenses_paid"]) == 400.00
    assert float(ps2["total_expenses"]) == 550.00
    assert float(ps2["money_left_present"]) == 450.00  # 1000 - 150 - 400 = 450

    # 5. Admin reverts Borrowed Expense back to UNPAID
    unpay_res = client.post(f"/expenses/{borrowed_id}/unpay", headers=admin_headers)
    assert unpay_res.status_code == 200
    assert unpay_res.json()["paid"] is False

    ps3 = client.get(f"/summary/period?period=week&date={d}", headers=admin_headers).json()
    assert float(ps3["money_left_present"]) == 850.00
    assert float(ps3["borrowed_expenses_unpaid"]) == 400.00


def test_partial_payments_in_bits_for_sales_and_expenses_and_locked_days(client, admin_headers, db_session):
    """Verifies that:
    1. Borrowed sales can be paid in bits (partial payments), adding each bit immediately to Money We Have.
    2. Borrowed expenses can be paid in bits, subtracting each bit immediately from Money We Have.
    3. Locked days do NOT cancel out borrowed sale or borrowed expense payments.
    4. Old/unseeded rows with amount_paid=None (NULL) work safely and existing paid items can reapply deductions."""
    from app.models import EggEvent, Expense

    d = "2026-11-15"
    client.patch(
        "/settings",
        json={"beginning_money": 1000.00, "beginning_eggs": 500},
        headers=admin_headers,
    )

    # Create a borrowed sale of GH₵ 300.00 and a borrowed expense of GH₵ 500.00 on day d
    sale_res = client.post(
        "/events",
        json={"type": "sold", "eggs": 60, "amount": 300.00, "is_borrowed": True, "business_date": d, "note": "Kofi Credit"},
        headers=admin_headers,
    )
    assert sale_res.status_code == 201
    sale_id = sale_res.json()["id"]
    assert sale_res.json()["paid"] is False
    assert float(sale_res.json()["amount_paid"]) == 0.00
    assert float(sale_res.json()["amount_remaining"]) == 300.00
    assert sale_res.json()["payment_status"] == "unpaid"

    exp_res = client.post(
        "/expenses",
        json={"category": "feed", "name": "Credit Feed", "quantity": "5 bags", "amount": 500.00, "is_borrowed": True, "business_date": d},
        headers=admin_headers,
    )
    assert exp_res.status_code == 201
    exp_id = exp_res.json()["id"]

    # Simulate an old/unseeded database row by setting amount_paid = None (NULL) directly in DB
    ev_obj = db_session.get(EggEvent, sale_id)
    exp_obj = db_session.get(Expense, exp_id)
    ev_obj.amount_paid = None
    exp_obj.amount_paid = None
    db_session.commit()

    # Also lock day d (simulating the exact scenario where BeginningEntry auto-filled actual_revenue=0, actual_expenses=500)
    lock_res = client.post(
        f"/closings/{d}",
        json={"counted_eggs": 440, "actual_revenue": 0.00, "actual_expenses": 500.00, "actual_sold_eggs": 60},
        headers=admin_headers,
    )
    assert lock_res.status_code == 200

    # Before any payments: Money We Have must still be 1000.00 (unpaid borrowed items NOT added or deducted)
    ps0 = client.get(f"/summary/period?period=all&date={d}", headers=admin_headers).json()
    assert float(ps0["money_left_present"]) == 1000.00
    assert float(ps0["borrowed_unpaid_amount"]) == 300.00
    assert float(ps0["borrowed_expenses_unpaid"]) == 500.00

    # 1. Customer pays first bit of GH₵ 100.00 out of 300.00
    pay_sale_bit1 = client.post(
        f"/events/{sale_id}/pay",
        json={"amount": 100.00, "note": "First installment"},
        headers=admin_headers,
    )
    assert pay_sale_bit1.status_code == 200
    s_data1 = pay_sale_bit1.json()
    assert s_data1["paid"] is False
    assert s_data1["payment_status"] == "partial"
    assert float(s_data1["amount_paid"]) == 100.00
    assert float(s_data1["amount_remaining"]) == 200.00
    assert len(s_data1["payments"]) == 1

    ps1 = client.get(f"/summary/period?period=all&date={d}", headers=admin_headers).json()
    assert float(ps1["money_left_present"]) == 1100.00  # 1000 + 100
    assert float(ps1["borrowed_unpaid_amount"]) == 200.00  # 300 - 100

    # 2. Farm pays first bit of GH₵ 200.00 out of 500.00 borrowed expense
    pay_exp_bit1 = client.post(
        f"/expenses/{exp_id}/pay",
        json={"amount": 200.00, "note": "Part payment 1"},
        headers=admin_headers,
    )
    assert pay_exp_bit1.status_code == 200
    e_data1 = pay_exp_bit1.json()
    assert e_data1["paid"] is False
    assert e_data1["payment_status"] == "partial"
    assert float(e_data1["amount_paid"]) == 200.00
    assert float(e_data1["amount_remaining"]) == 300.00

    ps2 = client.get(f"/summary/period?period=all&date={d}", headers=admin_headers).json()
    assert float(ps2["money_left_present"]) == 900.00  # 1100 - 200 = 900!
    assert float(ps2["borrowed_expenses_unpaid"]) == 300.00  # 500 - 200
    assert float(ps2["borrowed_expenses_paid"]) == 200.00

    # 3. Farm pays remaining GH₵ 300.00 on borrowed expense
    pay_exp_bit2 = client.post(f"/expenses/{exp_id}/pay", headers=admin_headers)
    assert pay_exp_bit2.status_code == 200
    assert pay_exp_bit2.json()["paid"] is True
    assert pay_exp_bit2.json()["payment_status"] == "paid"
    assert float(pay_exp_bit2.json()["amount_paid"]) == 500.00
    assert float(pay_exp_bit2.json()["amount_remaining"]) == 0.00

    ps3 = client.get(f"/summary/period?period=all&date={d}", headers=admin_headers).json()
    assert float(ps3["money_left_present"]) == 600.00  # 900 - 300 = 600!
    assert float(ps3["borrowed_expenses_unpaid"]) == 0.00

    # 4. Adjust an already-paid expense back to partially paid (set_paid_amount = 150.00)
    adj_res = client.post(
        f"/expenses/{exp_id}/pay",
        json={"set_paid_amount": 150.00, "note": "Corrected to 150 paid"},
        headers=admin_headers,
    )
    assert adj_res.status_code == 200
    assert adj_res.json()["paid"] is False
    assert adj_res.json()["payment_status"] == "partial"
    assert float(adj_res.json()["amount_paid"]) == 150.00
    assert float(adj_res.json()["amount_remaining"]) == 350.00

    ps4 = client.get(f"/summary/period?period=all&date={d}", headers=admin_headers).json()
    assert float(ps4["money_left_present"]) == 950.00  # 1000 + 100 (sale bit) - 150 (expense bit) = 950.00

    # 5. Log JUST MONEY BORROWED (0 eggs) on an open day:
    # Should immediately REDUCE Money We Have by 250.00 (950.00 -> 700.00),
    # and as they pay in bits, Money We Have INCREASES by each bit paid!
    d2 = "2026-11-16"
    money_loan_res = client.post(
        "/events",
        json={
            "type": "sold",
            "eggs": 0,
            "amount": 250.00,
            "is_borrowed": True,
            "business_date": d2,
            "note": "Cash borrowed by Yaw",
        },
        headers=admin_headers,
    )
    assert money_loan_res.status_code == 201
    loan_id = money_loan_res.json()["id"]
    assert money_loan_res.json()["eggs"] == 0
    assert money_loan_res.json()["exclude_from_stock"] is True
    assert float(money_loan_res.json()["amount_remaining"]) == 250.00

    # Immediately after lending GH₵ 250.00: Money We Have drops from 950.00 to 700.00
    ps_before_repay = client.get(f"/summary/period?period=all&date={d2}", headers=admin_headers).json()
    assert float(ps_before_repay["money_left_present"]) == 700.00  # 950 - 250 = 700.00

    # Yaw pays GH₵ 100.00 in bits -> Money We Have increases from 700.00 to 800.00
    pay_loan_bit = client.post(
        f"/events/{loan_id}/pay",
        json={"amount": 100.00, "note": "Yaw partial repayment"},
        headers=admin_headers,
    )
    assert pay_loan_bit.status_code == 200
    assert float(pay_loan_bit.json()["amount_paid"]) == 100.00
    assert float(pay_loan_bit.json()["amount_remaining"]) == 150.00

    ps5 = client.get(f"/summary/period?period=all&date={d2}", headers=admin_headers).json()
    assert float(ps5["money_left_present"]) == 800.00  # 700 + 100 = 800.00
    assert ps5["closing_eggs"] == 440  # Egg stock completely unaffected by money-only loan

    # Yaw pays the remaining GH₵ 150.00 -> Money We Have increases from 800.00 back to 950.00
    pay_loan_rest = client.post(f"/events/{loan_id}/pay", headers=admin_headers)
    assert pay_loan_rest.status_code == 200
    assert pay_loan_rest.json()["paid"] is True
    ps6 = client.get(f"/summary/period?period=all&date={d2}", headers=admin_headers).json()
    assert float(ps6["money_left_present"]) == 950.00  # 800 + 150 = 950.00


def test_manual_day_adjustments_propagate_across_all_systems(client, admin_headers, db_session):
    """Verifies that manually editing a particular day's Received Eggs, Sold Eggs, and Expenses
    propagates across Daily Book, subsequent days' opening/closing stock, Period Summary,
    Money We Have, Reports, Negative Stock Guard, Audit Log, and cleanly reverts on reset."""
    from sqlalchemy import select

    from app.models import AuditLog

    d1 = "2026-12-01"
    d2 = "2026-12-02"

    # Reset beginning balances
    client.patch(
        "/settings",
        json={"beginning_eggs": 100, "target_present_money": "500.00"},
        headers=admin_headers,
    )

    # Raw entries on Day 1: received 200, sold 50 (GH₵ 100.00), expense GH₵ 20.00
    client.post("/events", json={"type": "received", "eggs": 200, "business_date": d1}, headers=admin_headers)
    client.post(
        "/events",
        json={"type": "sold", "eggs": 50, "amount": "100.00", "is_borrowed": False, "business_date": d1},
        headers=admin_headers,
    )
    client.post(
        "/expenses",
        json={"category": "feed", "name": "Feed", "amount": "20.00", "business_date": d1},
        headers=admin_headers,
    )

    # Baseline check before manual adjustments
    b1_base = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_base["opening"] == 100
    assert b1_base["gotten"] == 200
    assert b1_base["sold"] == 50
    assert b1_base["closing"] == 250  # 100 + 200 - 50
    assert float(b1_base["total_expenses"]) == 20.00
    assert float(b1_base["net_margin"]) == 80.00

    b2_base = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_base["opening"] == 250

    # Apply manual adjustments on Day 1 (unlocked):
    # Received: 200 -> 260 (+60), Sold: 50 -> 80 (+30), Expenses: 20.00 -> 45.00 (+25.00)
    # Net egg delta on d1 = +60 - 30 = +30 -> closing becomes 280
    adj_res = client.put(
        f"/closings/{d1}/adjustments",
        json={
            "actual_received_eggs": 260,
            "actual_sold_eggs": 80,
            "actual_expenses": "45.00",
        },
        headers=admin_headers,
    )
    assert adj_res.status_code == 200
    adj_data = adj_res.json()
    assert adj_data["locked"] is False
    assert adj_data["has_manual_adjustments"] is True
    assert adj_data["actual_received_eggs"] == 260
    assert adj_data["actual_sold_eggs"] == 80
    assert float(adj_data["actual_expenses"]) == 45.00
    assert adj_data["recorded_received_eggs"] == 200
    assert adj_data["recorded_sold_eggs"] == 50

    # 1. Day 1 Daily Book reflects adjusted values while keeping recorded values intact
    b1 = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1["locked"] is False
    assert b1["has_manual_adjustments"] is True
    assert b1["gotten"] == 260
    assert b1["sold"] == 80
    assert b1["closing"] == 280  # 100 + 260 - 80
    assert float(b1["total_expenses"]) == 45.00
    assert float(b1["cash_spent"]) == 45.00
    assert float(b1["net_margin"]) == 55.00  # 100 - 45
    assert b1["recorded_gotten"] == 200
    assert b1["recorded_sold"] == 50
    assert float(b1["recorded_expenses"]) == 20.00

    # 2. Day 2 Opening & Closing Stock automatically shift to 280
    b2 = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2["opening"] == 280
    assert b2["closing"] == 280

    # 3. Period Summary (End of Day & Money We Have) reflects all adjustments
    ps = client.get(f"/summary/period?period=custom&from={d1}&to={d2}", headers=admin_headers).json()
    assert ps["gotten_eggs"] == 260
    assert ps["sold_eggs"] == 80
    assert ps["closing_eggs"] == 280
    assert float(ps["total_expenses"]) == 45.00
    assert float(ps["cash_spent"]) == 45.00
    # Money We Have = 500 + 100 - 45 = 555.00 (was 580.00 before +25 expense adjustment)
    assert float(ps["money_left_present"]) == 555.00

    d1_stock = next(r for r in ps["daily_egg_stock"] if r["date"] == d1)
    d2_stock = next(r for r in ps["daily_egg_stock"] if r["date"] == d2)
    assert d1_stock["received_eggs"] == 260
    assert d1_stock["sold_eggs"] == 80
    assert d1_stock["closing_eggs"] == 280
    assert d2_stock["opening_eggs"] == 280
    assert d2_stock["closing_eggs"] == 280

    d1_fin = next(r for r in ps["daily_financials"] if r["date"] == d1)
    d2_fin = next(r for r in ps["daily_financials"] if r["date"] == d2)
    assert float(d1_fin["cash_spent"]) == 45.00
    assert float(d1_fin["total_expenses"]) == 45.00
    assert float(d1_fin["closing_money"]) == 555.00
    assert float(d2_fin["opening_money"]) == 555.00

    # 4. Reports reflect the adjusted Day 1 and cascaded Day 2
    rep = client.get(f"/reports?from={d1}&to={d2}", headers=admin_headers).json()
    r1 = next(r for r in rep if r["business_date"] == d1)
    r2 = next(r for r in rep if r["business_date"] == d2)
    assert r1["gotten"] == 260
    assert r1["sold"] == 80
    assert r1["closing"] == 280
    assert float(r1["total_expenses"]) == 45.00
    assert r2["opening"] == 280

    # 5. Negative stock guard on Day 2 respects adjusted stock (280 available: selling 281 fails)
    over_sale = client.post(
        "/events",
        json={"type": "sold", "eggs": 281, "amount": "300.00", "business_date": d2},
        headers=admin_headers,
    )
    assert over_sale.status_code == 400

    # 6. Audit log recorded the manual adjustment
    audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "day.manual_adjust", AuditLog.record_id == d1)
    ).all()
    assert len(audits) >= 1

    # 7. Reset to recorded reverts everything cleanly
    reset_res = client.delete(f"/closings/{d1}/adjustments", headers=admin_headers)
    assert reset_res.status_code == 200
    assert reset_res.json()["has_manual_adjustments"] is False

    b1_reset = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_reset["gotten"] == 200
    assert b1_reset["sold"] == 50
    assert b1_reset["closing"] == 250
    assert float(b1_reset["total_expenses"]) == 20.00

    b2_reset = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_reset["opening"] == 250

    ps_reset = client.get(f"/summary/period?period=custom&from={d1}&to={d2}", headers=admin_headers).json()
    assert float(ps_reset["money_left_present"]) == 580.00
    assert ps_reset["closing_eggs"] == 250



def test_manual_day_adjustments_propagate_and_reset(client, admin_headers, db_session):
    """Tests per-day manual adjustments (received eggs, sold eggs, expenses) without locking,
    ensuring propagation to daily book, next-day opening stock, period summary, money on hand,
    reports, stock validation, audit log, and clean reset."""
    from app.models import AuditLog

    d1 = "2026-04-01"
    d2 = "2026-04-02"

    # Reset beginning balances
    client.patch(
        "/settings",
        json={"beginning_eggs": 100, "beginning_money": "500.00"},
        headers=admin_headers,
    )

    # Record raw entries on d1: +200 received, -50 sold (GH₵ 75), -20 expense
    # Raw closing on d1 = 100 + 200 - 50 = 250; raw net cash on d1 = +55 -> 555.00
    client.post("/events", json={"type": "received", "eggs": 200, "business_date": d1}, headers=admin_headers)
    client.post(
        "/events",
        json={"type": "sold", "eggs": 50, "amount": "75.00", "is_borrowed": False, "business_date": d1},
        headers=admin_headers,
    )
    client.post(
        "/expenses",
        json={"category": "feed", "name": "Feed", "amount": "20.00", "business_date": d1},
        headers=admin_headers,
    )

    # Record raw sale on d2: -30 sold (GH₵ 45)
    client.post(
        "/events",
        json={"type": "sold", "eggs": 30, "amount": "45.00", "is_borrowed": False, "business_date": d2},
        headers=admin_headers,
    )

    # Apply manual adjustments on d1 (unlocked):
    # received: 200 -> 120, sold: 50 -> 80, expenses: 20.00 -> 35.00
    # Adjusted d1 closing = 100 + 120 - 80 = 140
    adj_res = client.put(
        f"/closings/{d1}/adjustments",
        json={
            "actual_received_eggs": 120,
            "actual_sold_eggs": 80,
            "actual_expenses": "35.00",
        },
        headers=admin_headers,
    )
    assert adj_res.status_code == 200
    adj_data = adj_res.json()
    assert adj_data["locked"] is False
    assert adj_data["has_manual_adjustments"] is True
    assert adj_data["actual_received_eggs"] == 120
    assert adj_data["actual_sold_eggs"] == 80
    assert float(adj_data["actual_expenses"]) == 35.00
    assert adj_data["recorded_received_eggs"] == 200
    assert adj_data["recorded_sold_eggs"] == 50
    assert float(adj_data["recorded_expenses"]) == 20.00

    # 1. Daily book for d1 reflects adjusted values
    b1 = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1["locked"] is False
    assert b1["has_manual_adjustments"] is True
    assert b1["gotten"] == 120
    assert b1["sold"] == 80
    assert b1["closing"] == 140
    assert float(b1["total_expenses"]) == 35.00
    assert float(b1["cash_spent"]) == 35.00
    assert float(b1["net_margin"]) == 40.00  # 75 - 35
    assert b1["recorded_gotten"] == 200
    assert b1["recorded_sold"] == 50
    assert float(b1["recorded_expenses"]) == 20.00

    # 2. Next day (d2) opening and closing shift accordingly
    b2 = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2["opening"] == 140
    assert b2["closing"] == 110  # 140 - 30

    # 3. Period summary reflects adjusted eggs, expenses, Money We Have, and daily breakdown
    ps = client.get(f"/summary/period?period=custom&from={d1}&to={d2}", headers=admin_headers).json()
    assert ps["opening_eggs"] == 100
    assert ps["gotten_eggs"] == 120
    assert ps["sold_eggs"] == 110  # 80 (d1) + 30 (d2)
    assert ps["closing_eggs"] == 110
    assert float(ps["total_expenses"]) == 35.00
    assert float(ps["cash_spent"]) == 35.00
    assert float(ps["money_left_present"]) == 585.00  # 500 + 75 - 35 + 45

    egg_rows = {row["date"]: row for row in ps["daily_egg_stock"]}
    assert egg_rows[d1]["received_eggs"] == 120
    assert egg_rows[d1]["sold_eggs"] == 80
    assert egg_rows[d1]["closing_eggs"] == 140
    assert egg_rows[d2]["opening_eggs"] == 140
    assert egg_rows[d2]["closing_eggs"] == 110

    fin_rows = {row["date"]: row for row in ps["daily_financials"]}
    assert float(fin_rows[d1]["total_expenses"]) == 35.00
    assert float(fin_rows[d1]["closing_money"]) == 540.00  # 500 + 75 - 35
    assert float(fin_rows[d2]["opening_money"]) == 540.00
    assert float(fin_rows[d2]["closing_money"]) == 585.00

    # 4. Reports endpoint reflects adjusted d1 and cascaded d2
    rep = client.get(f"/reports?from={d1}&to={d2}", headers=admin_headers).json()
    assert len(rep) == 2
    assert rep[0]["gotten"] == 120
    assert rep[0]["sold"] == 80
    assert rep[0]["closing"] == 140
    assert float(rep[0]["total_expenses"]) == 35.00
    assert rep[1]["opening"] == 140
    assert rep[1]["closing"] == 110

    # 5. Negative stock protection on d2 uses adjusted stock (110 available, so selling 111 fails)
    neg_res = client.post(
        "/events",
        json={"type": "sold", "eggs": 111, "amount": "100.00", "is_borrowed": False, "business_date": d2},
        headers=admin_headers,
    )
    assert neg_res.status_code == 400

    # 6. Audit log recorded day.manual_adjust
    audit_actions = [a.action for a in db_session.query(AuditLog).all()]
    assert "day.manual_adjust" in audit_actions

    # 7. Reset back to recorded entries
    reset_res = client.delete(f"/closings/{d1}/adjustments", headers=admin_headers)
    assert reset_res.status_code == 200
    assert reset_res.json()["has_manual_adjustments"] is False

    b1_reset = client.get(f"/summary?date={d1}", headers=admin_headers).json()
    assert b1_reset["gotten"] == 200
    assert b1_reset["sold"] == 50
    assert b1_reset["closing"] == 250
    assert float(b1_reset["total_expenses"]) == 20.00

    b2_reset = client.get(f"/summary?date={d2}", headers=admin_headers).json()
    assert b2_reset["opening"] == 250
    assert b2_reset["closing"] == 220

    ps_reset = client.get(f"/summary/period?period=custom&from={d1}&to={d2}", headers=admin_headers).json()
    assert float(ps_reset["money_left_present"]) == 600.00  # 500 + 75 - 20 + 45






