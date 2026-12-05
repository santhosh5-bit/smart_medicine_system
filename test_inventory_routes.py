"""
test_inventory_routes.py
Tests routes/inventory_routes.py with Flask's test client (no server needed).
Temporary test records are removed at the end.
"""

from flask import Flask

import database
from routes.inventory_routes import inventory_bp

app = Flask(__name__)
app.register_blueprint(inventory_bp)
client = app.test_client()


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


new_med = None
new_supplier = None

try:
    print("--- Reading ---")
    r = client.get("/api/medicines")
    meds = data_of(r)
    check("GET /api/medicines returns 200 and 34 medicines (got %d)" % len(meds),
          r.status_code == 200 and len(meds) == 34)

    r = client.get("/api/medicines?status=LOW_STOCK")
    low = data_of(r)
    check("status filter works (%d low-stock)" % len(low),
          len(low) >= 1 and all(m["status"] == "LOW_STOCK" for m in low))

    r = client.get("/api/medicines?search=para")
    check("search filter finds Paracetamol",
          any(m["name"] == "Paracetamol" for m in data_of(r)))

    r = client.get("/api/medicines?category=Antibiotic")
    check("category filter works",
          all(m["category"] == "Antibiotic" for m in data_of(r)) and len(data_of(r)) > 0)

    para = [m for m in meds if m["name"] == "Paracetamol"][0]
    r = client.get("/api/medicines/%d" % para["medicine_id"])
    check("GET one medicine includes its batches",
          r.status_code == 200 and len(data_of(r)["batches"]) >= 1)

    r = client.get("/api/medicines/99999")
    check("unknown medicine gives 404", r.status_code == 404 and not r.get_json()["success"])

    r = client.get("/api/medicines/next-code")
    check("next code is MED035", data_of(r)["medicine_code"] == "MED035")

    check("categories endpoint works", len(data_of(client.get("/api/categories"))) >= 10)
    s = data_of(client.get("/api/inventory/summary"))
    check("summary endpoint works (%d units)" % s["total_quantity"], s["total_quantity"] > 0)
    suppliers = data_of(client.get("/api/suppliers"))
    check("6 suppliers listed", len(suppliers) == 6)
    r = client.get("/api/batches?medicine_id=%d" % para["medicine_id"])
    batches = data_of(r)
    check("batch list for one medicine works (%d batches)" % len(batches), len(batches) >= 2)

    print()
    print("--- Validation ---")
    base = {"name": "Route Test Tablet", "category": "Test", "unit": "Strip",
            "unit_price": 12, "reorder_level": 5,
            "supplier_id": suppliers[0]["supplier_id"]}

    r = client.post("/api/medicines", json=dict(base, name=""))
    check("missing name gives 400 with a message ('%s')" % error_of(r),
          r.status_code == 400 and "required" in error_of(r))
    r = client.post("/api/medicines", json=dict(base, unit_price=-1))
    check("negative price gives 400", r.status_code == 400)
    r = client.post("/api/medicines", data="this is not json", content_type="text/plain")
    check("non-JSON body gives 400", r.status_code == 400)
    r = client.post("/api/medicines", json=dict(base, batch_number="R-0", expiry_date="2020-01-01", quantity=3))
    check("expired new batch gives 400", r.status_code == 400)

    print()
    print("--- Add, edit, batches, delete ---")
    r = client.post("/api/medicines", json=dict(
        base, batch_number="R-01", manufacture_date="2026-01-01",
        expiry_date="2030-01-01", quantity=40, purchase_price=8))
    new_med = data_of(r)["medicine_id"]
    check("POST medicine gives 201 with 40 units in stock",
          r.status_code == 201 and data_of(r)["sellable_stock"] == 40)

    r = client.put("/api/medicines/%d" % new_med, json=dict(base, reorder_level=50, unit_price=15))
    check("PUT medicine updates price and reorder level; status is LOW_STOCK",
          r.status_code == 200 and data_of(r)["unit_price"] == 15 and data_of(r)["status"] == "LOW_STOCK")

    r = client.post("/api/medicines/%d/batches" % new_med,
                    json={"batch_number": "R-02", "expiry_date": "2031-01-01", "quantity": 10})
    new_batch = data_of(r)["batch_id"]
    check("POST batch gives 201", r.status_code == 201)
    r = client.post("/api/medicines/%d/batches" % new_med,
                    json={"batch_number": "R-02", "expiry_date": "2031-01-01", "quantity": 1})
    check("duplicate batch number gives 400", r.status_code == 400)

    r = client.put("/api/batches/%d" % new_batch,
                   json={"batch_number": "R-02", "expiry_date": "2031-01-01", "quantity": 20})
    check("PUT batch changes quantity (stock becomes 60)",
          r.status_code == 200 and data_of(client.get("/api/medicines/%d" % new_med))["sellable_stock"] == 60)

    r = client.delete("/api/batches/%d" % new_batch)
    check("DELETE unsold batch works", r.status_code == 200)
    r = client.delete("/api/batches/%d" % batches[0]["batch_id"])
    check("batch with billing history cannot be deleted (400)", r.status_code == 400)
    r = client.put("/api/batches/99999", json={"batch_number": "X", "expiry_date": "2031-01-01", "quantity": 1})
    check("editing an unknown batch gives 404", r.status_code == 404)

    r = client.delete("/api/medicines/%d" % new_med)
    check("DELETE medicine works", r.status_code == 200)
    check("deleted medicine now gives 404",
          client.get("/api/medicines/%d" % new_med).status_code == 404)
    check("medicine list is back to 34", len(data_of(client.get("/api/medicines"))) == 34)

    print()
    print("--- Suppliers ---")
    sup = {"name": "Route Test Supplier", "phone": "9876543210",
           "email": "test@example.com", "lead_time_days": 4}
    r = client.post("/api/suppliers", json=sup)
    new_supplier = data_of(r)["supplier_id"]
    check("POST supplier gives 201", r.status_code == 201)
    check("duplicate supplier name gives 400", client.post("/api/suppliers", json=sup).status_code == 400)
    check("invalid email gives 400",
          client.post("/api/suppliers", json=dict(sup, name="Other", email="not-an-email")).status_code == 400)
    r = client.put("/api/suppliers/%d" % new_supplier, json=dict(sup, lead_time_days=7))
    updated = [x for x in data_of(client.get("/api/suppliers")) if x["supplier_id"] == new_supplier][0]
    check("PUT supplier changes lead time to 7", r.status_code == 200 and updated["lead_time_days"] == 7)
    check("editing an unknown supplier gives 404", client.put("/api/suppliers/99999", json=sup).status_code == 404)

finally:
    with database.db_session() as conn:
        if new_med is not None:
            conn.execute("DELETE FROM stock_movements WHERE medicine_id = ?", (new_med,))
            conn.execute("DELETE FROM medicine_batches WHERE medicine_id = ?", (new_med,))
            conn.execute("DELETE FROM medicines WHERE medicine_id = ?", (new_med,))
        if new_supplier is not None:
            conn.execute("DELETE FROM suppliers WHERE supplier_id = ?", (new_supplier,))

left = database.query_one(
    "SELECT (SELECT COUNT(*) FROM medicines WHERE name = 'Route Test Tablet') + "
    "(SELECT COUNT(*) FROM suppliers WHERE name = 'Route Test Supplier') AS c")["c"]
check("clean-up: temporary records removed", left == 0)
print("\nTest finished.")