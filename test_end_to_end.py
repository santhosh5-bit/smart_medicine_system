"""
test_end_to_end.py
Full-system test through the real Flask app (no server needed).
It makes real bills, checks that every module reacts, then cancels them and
verifies that the data is back exactly as it was.
Run python seed_data.py first for a clean start.
"""

import database
from app import app

client = app.test_client()
created = []


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def get(url):
    return client.get(url).get_json()["data"]


def stock_total():
    return database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]


def sales_rows():
    return database.query_one("SELECT COUNT(*) AS c FROM sales_history")["c"]


def forecast_row(name):
    return [r for r in get("/api/forecast")["items"] if r["name"] == name][0]


start_stock, start_sales = stock_total(), sales_rows()
start_bills = database.query_one("SELECT COUNT(*) AS c FROM bills")["c"]

try:
    print("--- 1. Billing reduces stock and feeds sales history ---")
    meds = {m["name"]: m for m in get("/api/medicines")}
    para, dolo = meds["Paracetamol"], meds["Dolo 650"]
    dash_before = get("/api/dashboard")["cards"]
    hist_before = get("/api/forecast/%d" % para["medicine_id"])["history"]["quantities"]

    r = client.post("/api/bills", json={
        "customer_name": "End To End", "items": [
            {"medicine_id": para["medicine_id"], "quantity": 10},
            {"medicine_id": dolo["medicine_id"], "quantity": 5}]})
    bill = r.get_json()["data"]
    created.append(bill["bill_id"])
    check("bill created (%s)" % bill["bill_number"], r.status_code == 201)
    check("stock reduced by 15 units in total", stock_total() == start_stock - 15)
    check("2 rows added to sales_history", sales_rows() == start_sales + 2)
    check("inventory page shows Paracetamol reduced by 10",
          {m["name"]: m for m in get("/api/medicines")}["Paracetamol"]["sellable_stock"] == para["sellable_stock"] - 10)

    print()
    print("--- 2. Dashboard reacts ---")
    dash_after = get("/api/dashboard")["cards"]
    check("today's sales increased by the bill total",
          abs(dash_after["today_sales"] - dash_before["today_sales"] - bill["total"]) < 0.05)
    check("today's bill count went up by 1", dash_after["today_bills"] == dash_before["today_bills"] + 1)
    check("total quantity went down by 15", dash_after["total_quantity"] == dash_before["total_quantity"] - 15)
    check("new bill is the first in recent bills",
          get("/api/dashboard")["recent_bills"][0]["bill_id"] == bill["bill_id"])

    print()
    print("--- 3. Forecast and reorder use the lower stock ---")
    p_after = forecast_row("Paracetamol")
    check("Paracetamol now has %d units and stock-out in %s days" % (p_after["sellable_stock"], p_after["days_until_stockout"]),
          p_after["sellable_stock"] == para["sellable_stock"] - 10)
    reorder = {r["name"]: r for r in get("/api/reorder")["items"]}
    check("reorder recommends Paracetamol (qty %d)" % reorder["Paracetamol"]["recommended_qty"],
          reorder["Paracetamol"]["needs_reorder"] and reorder["Paracetamol"]["recommended_qty"] > 0)
    check("forecast history ignores today (bill not in the history yet)",
          get("/api/forecast/%d" % para["medicine_id"])["history"]["quantities"] == hist_before)

    print()
    print("--- 4. FEFO takes the earliest-expiry batch first ---")
    items = get("/api/bills/%d" % bill["bill_id"])["items"]
    para_batch = [i for i in items if i["medicine_id"] == para["medicine_id"]][0]
    live = [b for b in get("/api/batches?medicine_id=%d" % para["medicine_id"]) if b["days_to_expiry"] >= 0]
    first_batch = sorted(live, key=lambda b: b["expiry_date"])[0]
    check("sold from the earliest-expiry batch (%s)" % para_batch["batch_number"],
          para_batch["batch_id"] == first_batch["batch_id"])

    print()
    print("--- 5. Cancelling restores everything ---")
    r = client.post("/api/bills/%d/cancel" % bill["bill_id"])
    check("bill cancelled", r.status_code == 200 and r.get_json()["data"]["status"] == "CANCELLED")
    check("stock fully restored", stock_total() == start_stock)
    check("sales history removed", sales_rows() == start_sales)
    check("dashboard sales back to the starting value",
          abs(get("/api/dashboard")["cards"]["today_sales"] - dash_before["today_sales"]) < 0.05)
    check("cancelling twice is rejected", client.post("/api/bills/%d/cancel" % bill["bill_id"]).status_code == 400)
    check("stock was not restored twice", stock_total() == start_stock)

    print()
    print("--- 6. A big sale triggers a shortage alert ---")
    omep = meds["Omeprazole"]
    all_units = omep["sellable_stock"]
    r = client.post("/api/bills", json={"items": [{"medicine_id": omep["medicine_id"], "quantity": all_units}]})
    big = r.get_json()["data"]
    created.append(big["bill_id"])
    check("selling all Omeprazole works", r.status_code == 201)
    check("Omeprazole is now OUT_OF_STOCK",
          {m["name"]: m for m in get("/api/medicines")}["Omeprazole"]["status"] == "OUT_OF_STOCK")
    titles = [a["title"] for a in get("/api/dashboard")["alerts"]["items"]]
    check("dashboard shows an out-of-stock alert for Omeprazole", any("Omeprazole" in t and "out of stock" in t for t in titles))
    check("selling one more unit is refused",
          client.post("/api/bills", json={"items": [{"medicine_id": omep["medicine_id"], "quantity": 1}]}).status_code == 400)
    client.post("/api/bills/%d/cancel" % big["bill_id"])
    check("cancelling brings Omeprazole back in stock",
          {m["name"]: m for m in get("/api/medicines")}["Omeprazole"]["sellable_stock"] == all_units)

    print()
    print("--- 7. Expiry module ---")
    exp = get("/api/expiry")
    check("expired Cetirizine batch is reported", any(r["risk_level"] == "EXPIRED" and r["medicine_name"] == "Cetirizine" for r in exp["items"]))
    check("expired stock is not sellable",
          client.post("/api/bills", json={"items": [{"medicine_id": meds["Cetirizine"]["medicine_id"],
                                                     "quantity": meds["Cetirizine"]["sellable_stock"] + 1}]}).status_code == 400)
    check("windows 30 <= 60 <= 90",
          exp["summary"]["windows"]["within_30"]["batches"] <= exp["summary"]["windows"]["within_60"]["batches"]
          <= exp["summary"]["windows"]["within_90"]["batches"])

    print()
    print("--- 8. Threshold vs forecast ---")
    cmp_ = get("/api/forecast/comparison")["summary"]
    check("forecast found %d shortage(s) the threshold missed, threshold gave %d false alarm(s)" % (
        cmp_["missed_by_threshold"], cmp_["false_alarms"]), cmp_["missed_by_threshold"] >= 2 and cmp_["false_alarms"] >= 1)

    print()
    print("--- 9. All pages and APIs respond ---")
    for url in ["/", "/inventory", "/billing", "/forecasting", "/expiry", "/reorder", "/analytics", "/settings"]:
        check("page %s loads" % url, client.get(url).status_code == 200)

finally:
    for bill_id in created:
        row = database.query_one("SELECT bill_number, status FROM bills WHERE bill_id = ?", (bill_id,))
        if not row:
            continue
        if row["status"] == "CONFIRMED":
            client.post("/api/bills/%d/cancel" % bill_id)
        with database.db_session() as conn:
            conn.execute("DELETE FROM stock_movements WHERE reference = ?", (row["bill_number"],))
            conn.execute("DELETE FROM bills WHERE bill_id = ?", (bill_id,))

print()
check("clean-up: stock identical to the start", stock_total() == start_stock)
check("clean-up: sales history and bill counts identical to the start",
      sales_rows() == start_sales
      and database.query_one("SELECT COUNT(*) AS c FROM bills")["c"] == start_bills)
print("\nEnd-to-end test finished. All test bills were removed.")