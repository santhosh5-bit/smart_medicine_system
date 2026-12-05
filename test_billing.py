"""
test_billing.py
Automatic test for services/billing_service.py.
It creates temporary bills, checks stock deduction, FEFO, validation and
cancellation, then removes every test bill so your data is left unchanged.
Requires the database created by seed_data.py.
"""

import database
from services import billing_service as billing
from services import inventory_service as inv

created_ids = []


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def raises(func, *args):
    try:
        func(*args)
    except ValueError:
        return True
    return False


def find(name):
    return [m for m in inv.list_medicines() if m["name"] == name][0]


def stock(medicine_id):
    return inv.get_medicine(medicine_id)["sellable_stock"]


def batch_quantities(medicine_id):
    return {b["batch_id"]: b["quantity"] for b in inv.list_batches(medicine_id=medicine_id)}


def count(table):
    return database.query_one("SELECT COUNT(*) AS c FROM %s" % table)["c"]


def make_bill(data):
    bill = billing.create_bill(data)
    created_ids.append(bill["bill_id"])
    return bill


start_stock = database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]
start_bills = count("bills")
start_sales = count("sales_history")

para = find("Paracetamol")
dolo = find("Dolo 650")
cetirizine = find("Cetirizine")
para_id, dolo_id, cet_id = para["medicine_id"], dolo["medicine_id"], cetirizine["medicine_id"]

try:
    # ----- 1. Create a normal bill -----
    para_before, dolo_before = stock(para_id), stock(dolo_id)
    bill = make_bill({
        "customer_name": "Test Customer", "customer_phone": "9876543210", "discount": 10,
        "items": [{"medicine_id": para_id, "quantity": 5}, {"medicine_id": dolo_id, "quantity": 2}],
    })
    expected_subtotal = round(5 * para["unit_price"] + 2 * dolo["unit_price"], 2)
    check("bill number looks right (%s)" % bill["bill_number"], bill["bill_number"].startswith("BILL-"))
    check("subtotal %.2f, discount 10, total %.2f" % (bill["subtotal"], bill["total"]),
          bill["subtotal"] == expected_subtotal and bill["total"] == round(expected_subtotal - 10, 2))
    check("Paracetamol stock reduced by 5", stock(para_id) == para_before - 5)
    check("Dolo 650 stock reduced by 2", stock(dolo_id) == dolo_before - 2)
    check("bill status is CONFIRMED", bill["status"] == "CONFIRMED")
    sales_rows = database.query_one(
        "SELECT COUNT(*) AS c FROM sales_history WHERE bill_id = ?", (bill["bill_id"],))["c"]
    check("2 sales_history rows saved", sales_rows == 2)
    sale_moves = database.query_one(
        "SELECT COUNT(*) AS c FROM stock_movements WHERE reference = ? AND movement_type = 'SALE'",
        (bill["bill_number"],))["c"]
    check("2 SALE stock movements saved", sale_moves == 2)

    # ----- 2. Cancel it: stock restored exactly once -----
    cancelled = billing.cancel_bill(bill["bill_id"])
    check("cancelled bill status is CANCELLED", cancelled["status"] == "CANCELLED")
    check("stock fully restored after cancel",
          stock(para_id) == para_before and stock(dolo_id) == dolo_before)
    check("sales_history removed for cancelled bill",
          database.query_one("SELECT COUNT(*) AS c FROM sales_history WHERE bill_id = ?",
                             (bill["bill_id"],))["c"] == 0)
    restore_moves = database.query_one(
        "SELECT COUNT(*) AS c FROM stock_movements WHERE reference = ? AND movement_type = 'CANCEL_RESTORE'",
        (bill["bill_number"],))["c"]
    check("2 CANCEL_RESTORE movements saved", restore_moves == 2)
    check("cancelling twice is rejected", raises(billing.cancel_bill, bill["bill_id"]))
    check("stock not restored twice", stock(para_id) == para_before)

    # ----- 3. FEFO across two batches -----
    original = batch_quantities(para_id)
    live = [b for b in inv.list_batches(medicine_id=para_id)
            if b["quantity"] > 0 and b["days_to_expiry"] >= 0]
    first, second = live[0], live[1]
    request = first["quantity"] + 3

    preview = billing.preview_fefo(para_id, request)
    check("preview uses 2 batches, earliest expiry first",
          len(preview["allocations"]) == 2 and preview["allocations"][0]["batch_id"] == first["batch_id"])

    fefo_bill = make_bill({"items": [{"medicine_id": para_id, "quantity": request}]})
    after = batch_quantities(para_id)
    check("earliest-expiry batch emptied first", after[first["batch_id"]] == 0)
    check("remaining 3 units taken from next batch",
          after[second["batch_id"]] == second["quantity"] - 3)
    check("bill has 2 item rows (one per batch)", len(fefo_bill["items"]) == 2)
    billing.cancel_bill(fefo_bill["bill_id"])
    check("every batch restored to its original quantity", batch_quantities(para_id) == original)

    # ----- 4. Duplicate lines are merged -----
    before = stock(para_id)
    dup = make_bill({"items": [{"medicine_id": para_id, "quantity": 2},
                               {"medicine_id": para_id, "quantity": 3}]})
    check("duplicate lines merged: stock reduced by 5", stock(para_id) == before - 5)
    billing.cancel_bill(dup["bill_id"])

    # ----- 5. Expired batch is never sold -----
    sellable = stock(cet_id)
    expired_before = inv.get_medicine(cet_id)["expired_stock"]
    check("cannot sell more than sellable stock (expired batch excluded)",
          raises(billing.create_bill, {"items": [{"medicine_id": cet_id, "quantity": sellable + 1}]}))
    all_bill = make_bill({"items": [{"medicine_id": cet_id, "quantity": sellable}]})
    med_after = inv.get_medicine(cet_id)
    check("selling all sellable Cetirizine gives OUT_OF_STOCK", med_after["status"] == "OUT_OF_STOCK")
    check("expired Cetirizine units were not touched", med_after["expired_stock"] == expired_before)
    billing.cancel_bill(all_bill["bill_id"])
    check("Cetirizine stock restored", stock(cet_id) == sellable)

    # ----- 6. Atomic: one bad line cancels the whole bill -----
    bills_now = count("bills")
    para_now = stock(para_id)
    check("bill with one impossible line is rejected",
          raises(billing.create_bill, {"items": [{"medicine_id": para_id, "quantity": 1},
                                                 {"medicine_id": dolo_id, "quantity": 999999}]}))
    check("nothing saved: Paracetamol not deducted, no bill created",
          stock(para_id) == para_now and count("bills") == bills_now)

    # ----- 7. Validation -----
    ok_item = [{"medicine_id": para_id, "quantity": 1}]
    check("rejects empty bill", raises(billing.create_bill, {"items": []}))
    check("rejects quantity 0", raises(billing.create_bill, {"items": [{"medicine_id": para_id, "quantity": 0}]}))
    check("rejects fractional quantity", raises(billing.create_bill, {"items": [{"medicine_id": para_id, "quantity": 1.5}]}))
    check("rejects unknown medicine", raises(billing.create_bill, {"items": [{"medicine_id": 99999, "quantity": 1}]}))
    check("rejects discount above subtotal", raises(billing.create_bill, {"items": ok_item, "discount": 99999}))
    check("rejects invalid phone", raises(billing.create_bill, {"items": ok_item, "customer_phone": "12"}))

    # ----- 8. Reading -----
    check("bill search finds the test customer",
          any(b["customer_name"] == "Test Customer" for b in billing.list_bills(search="Test Customer")))
    check("cancelled filter works",
          all(b["status"] == "CANCELLED" for b in billing.list_bills(status="CANCELLED")))
    summary = billing.sales_summary()
    check("sales summary: today Rs. %.2f, month Rs. %.2f" % (summary["today_sales"], summary["month_sales"]),
          summary["month_sales"] >= summary["today_sales"])
    check("medicine search for billing works", len(billing.search_medicines("para")) >= 1)

finally:
    # ----- Remove every test bill so the data is left exactly as before -----
    for bill_id in created_ids:
        row = database.query_one("SELECT bill_number, status FROM bills WHERE bill_id = ?", (bill_id,))
        if row and row["status"] == "CONFIRMED":
            billing.cancel_bill(bill_id)
        if row:
            with database.db_session() as conn:
                conn.execute("DELETE FROM stock_movements WHERE reference = ?", (row["bill_number"],))
                conn.execute("DELETE FROM bills WHERE bill_id = ?", (bill_id,))

end_stock = database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]
check("clean-up: total stock identical to the start", end_stock == start_stock)
check("clean-up: bill and sales counts identical to the start",
      count("bills") == start_bills and count("sales_history") == start_sales)
print("\nTest finished. All test bills were removed.")