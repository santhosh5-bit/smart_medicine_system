"""
test_billing_routes.py
Tests routes/billing_routes.py with Flask's test client (no server needed).
Temporary bills are removed at the end and stock is checked to be unchanged.
"""

from datetime import date

from flask import Flask

import database
from routes.billing_routes import billing_bp
from routes.inventory_routes import inventory_bp

app = Flask(__name__)
app.register_blueprint(billing_bp)
app.register_blueprint(inventory_bp)
client = app.test_client()

created = []


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


def stock_of(medicine_id):
    return data_of(client.get("/api/medicines/%d" % medicine_id))["sellable_stock"]


def count_bills():
    return database.query_one("SELECT COUNT(*) AS c FROM bills")["c"]


start_stock = database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]
start_bills = count_bills()
start_sales = database.query_one("SELECT COUNT(*) AS c FROM sales_history")["c"]

try:
    print("--- Billing screen helpers ---")
    r = client.get("/api/billing/medicines")
    sellable = data_of(r)
    check("GET /api/billing/medicines returns 200 (%d medicines)" % len(sellable),
          r.status_code == 200 and len(sellable) > 0)
    check("only medicines with stock are listed",
          all(m["sellable_stock"] > 0 for m in sellable))
    found = data_of(client.get("/api/billing/medicines?search=para"))
    check("search finds Paracetamol", any(m["name"] == "Paracetamol" for m in found))
    para = [m for m in found if m["name"] == "Paracetamol"][0]
    para_id = para["medicine_id"]
    dolo_id = [m for m in sellable if m["name"] == "Dolo 650"][0]["medicine_id"]

    r = client.get("/api/billing/preview?medicine_id=%d&quantity=3" % para_id)
    p = data_of(r)
    check("FEFO preview works (batch %s)" % (p["allocations"][0]["batch_number"] if r.status_code == 200 else "?"),
          r.status_code == 200 and p["quantity"] == 3
          and p["line_total"] == round(3 * para["unit_price"], 2)
          and sum(a["take"] for a in p["allocations"]) == 3)
    check("preview changes no stock", stock_of(para_id) == para["sellable_stock"])
    check("preview of too many units gives 400",
          client.get("/api/billing/preview?medicine_id=%d&quantity=999999" % para_id).status_code == 400)
    check("preview without quantity gives 400",
          client.get("/api/billing/preview?medicine_id=%d" % para_id).status_code == 400)
    check("preview of unknown medicine gives 404",
          client.get("/api/billing/preview?medicine_id=99999&quantity=1").status_code == 404)

    print()
    print("--- Creating bills ---")
    para_before, dolo_before = stock_of(para_id), stock_of(dolo_id)
    r = client.post("/api/bills", json={
        "customer_name": "Route Test Customer", "customer_phone": "9876543210", "discount": 5,
        "items": [{"medicine_id": para_id, "quantity": 4}, {"medicine_id": dolo_id, "quantity": 2}]})
    bill = data_of(r)
    created.append(bill["bill_id"])
    check("POST /api/bills gives 201 (%s)" % bill["bill_number"],
          r.status_code == 201 and bill["status"] == "CONFIRMED")
    check("bill has 2 items and the right total",
          len(bill["items"]) >= 2
          and bill["total"] == round(4 * para["unit_price"]
                                     + 2 * [m for m in sellable if m["medicine_id"] == dolo_id][0]["unit_price"] - 5, 2))
    check("stock was deducted automatically",
          stock_of(para_id) == para_before - 4 and stock_of(dolo_id) == dolo_before - 2)
    check("bill includes pharmacy details for printing", bool(bill["pharmacy"]["name"]))

    bills_now = count_bills()
    r = client.post("/api/bills", json={"items": [{"medicine_id": para_id, "quantity": 1},
                                                  {"medicine_id": dolo_id, "quantity": 999999}]})
    check("bill with one impossible line gives 400 ('%s')" % error_of(r), r.status_code == 400)
    check("nothing was saved by the rejected bill",
          count_bills() == bills_now and stock_of(para_id) == para_before - 4)
    check("empty bill gives 400", client.post("/api/bills", json={"items": []}).status_code == 400)
    check("quantity 0 gives 400",
          client.post("/api/bills", json={"items": [{"medicine_id": para_id, "quantity": 0}]}).status_code == 400)
    check("unknown medicine gives 404",
          client.post("/api/bills", json={"items": [{"medicine_id": 99999, "quantity": 1}]}).status_code == 404)
    check("non-JSON body gives 400",
          client.post("/api/bills", data="not json", content_type="text/plain").status_code == 400)

    print()
    print("--- Reading bills ---")
    r = client.get("/api/bills/%d" % bill["bill_id"])
    check("GET one bill returns its items and pharmacy",
          r.status_code == 200 and len(data_of(r)["items"]) >= 2 and "pharmacy" in data_of(r))
    check("unknown bill gives 404", client.get("/api/bills/999999").status_code == 404)

    r = client.get("/api/bills?search=Route Test Customer")
    check("bill search finds the test customer",
          any(b["bill_id"] == bill["bill_id"] for b in data_of(r)))
    all_bills = data_of(client.get("/api/bills?limit=500"))
    check("history is newest first",
          all(all_bills[i]["created_at"] >= all_bills[i + 1]["created_at"] for i in range(len(all_bills) - 1)))
    check("limit works", len(data_of(client.get("/api/bills?limit=2"))) == 2)
    check("status filter CANCELLED works",
          all(b["status"] == "CANCELLED" for b in data_of(client.get("/api/bills?status=CANCELLED"))))
    check("invalid status gives 400", client.get("/api/bills?status=PENDING").status_code == 400)
    check("invalid date gives 400", client.get("/api/bills?date_from=31-12-2026").status_code == 400)
    today = date.today().strftime("%Y-%m-%d")
    todays = data_of(client.get("/api/bills?date_from=%s&date_to=%s" % (today, today)))
    check("date filter returns today's bills (%d)" % len(todays),
          any(b["bill_id"] == bill["bill_id"] for b in todays)
          and all(b["created_at"].startswith(today) for b in todays))
    s = data_of(client.get("/api/billing/summary"))
    check("sales summary works: today Rs. %.2f, month Rs. %.2f" % (s["today_sales"], s["month_sales"]),
          s["today_sales"] > 0 and s["month_sales"] >= s["today_sales"])

    print()
    print("--- Cancelling ---")
    r = client.post("/api/bills/%d/cancel" % bill["bill_id"])
    check("POST cancel gives 200 and status CANCELLED",
          r.status_code == 200 and data_of(r)["status"] == "CANCELLED")
    check("stock was restored",
          stock_of(para_id) == para_before and stock_of(dolo_id) == dolo_before)
    r = client.post("/api/bills/%d/cancel" % bill["bill_id"])
    check("cancelling again gives 400 ('%s')" % error_of(r), r.status_code == 400)
    check("stock is not restored twice", stock_of(para_id) == para_before)
    check("cancelling an unknown bill gives 404", client.post("/api/bills/999999/cancel").status_code == 404)
    check("cancelled bill is in the CANCELLED filter",
          any(b["bill_id"] == bill["bill_id"] for b in data_of(client.get("/api/bills?status=CANCELLED&limit=500"))))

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

end_stock = database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]
end_sales = database.query_one("SELECT COUNT(*) AS c FROM sales_history")["c"]
check("clean-up: total stock identical to the start", end_stock == start_stock)
check("clean-up: bill and sales counts identical to the start",
      count_bills() == start_bills and end_sales == start_sales)
print("\nTest finished. All test bills were removed.")