"""
test_reorder_routes.py
Tests routes/reorder_routes.py with Flask's test client (no server needed).
This test only reads data; it changes nothing.
"""

from flask import Flask

from routes.reorder_routes import reorder_bp

app = Flask(__name__)
app.register_blueprint(reorder_bp)
client = app.test_client()

PRIORITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "NONE": 4}


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


print("--- Recommendation table ---")
r = client.get("/api/reorder")
d = data_of(r)
items, summary = d["items"], d["summary"]
by_name = {x["name"]: x for x in items}
check("GET /api/reorder returns 200 and 34 medicines (got %d)" % len(items),
      r.status_code == 200 and len(items) == 34)
check("sorted by priority, most urgent first",
      all(PRIORITY_ORDER[items[i]["priority"]] <= PRIORITY_ORDER[items[i + 1]["priority"]]
          for i in range(len(items) - 1)))
check("quantity above 0 only when an order is needed",
      all((x["recommended_qty"] > 0) == x["needs_reorder"] for x in items))
check("every order has an order-by date, delivery date and reason",
      all(x["order_by_date"] and x["expected_delivery"] and x["reason"]
          for x in items if x["needs_reorder"]))
check("estimated cost = quantity x unit cost",
      all(abs(x["estimated_cost"] - x["recommended_qty"] * x["unit_cost"]) < 0.02 for x in items))
check("summary: %d need ordering, Rs. %.2f" % (summary["needs_reorder"], summary["total_cost"]),
      summary["needs_reorder"] == sum(1 for x in items if x["needs_reorder"])
      and summary["total"] == 34)
check("smart method finds shortages the threshold misses (%d)" % summary["missed_by_threshold"],
      summary["missed_by_threshold"] >= 2)
check("Paracetamol: threshold says IN_STOCK, but an order is recommended",
      by_name["Paracetamol"]["threshold_status"] == "IN_STOCK" and by_name["Paracetamol"]["needs_reorder"])
check("Domperidone is CRITICAL (runs out before delivery)", by_name["Domperidone"]["priority"] == "CRITICAL")
check("Warfarin needs no order", not by_name["Warfarin"]["needs_reorder"])

print()
print("--- Options ---")
needed = data_of(client.get("/api/reorder?only_needed=true"))
check("only_needed=true returns exactly the medicines to order (%d)" % len(needed["items"]),
      len(needed["items"]) == summary["needs_reorder"] and all(x["needs_reorder"] for x in needed["items"]))
check("only_needed=1 also works",
      len(data_of(client.get("/api/reorder?only_needed=1"))["items"]) == summary["needs_reorder"])
crit = data_of(client.get("/api/reorder?priority=CRITICAL"))
check("priority=CRITICAL returns only CRITICAL (%d)" % len(crit["items"]),
      len(crit["items"]) > 0 and all(x["priority"] == "CRITICAL" for x in crit["items"]))
check("search finds Paracetamol only",
      [x["name"] for x in data_of(client.get("/api/reorder?search=Paracetamol"))["items"]] == ["Paracetamol"])
more = data_of(client.get("/api/reorder?service_z=2.33"))["items"]
check("higher service level (Z=2.33) never lowers total safety stock",
      sum(x["safety_stock"] for x in more) >= sum(x["safety_stock"] for x in items))
longer = data_of(client.get("/api/reorder?review_days=60"))["items"]
check("longer review period (60 days) orders at least as many units",
      sum(x["recommended_qty"] for x in longer) >= sum(x["recommended_qty"] for x in items))

print()
print("--- Validation ---")
r = client.get("/api/reorder?review_days=0")
check("review_days=0 gives 400 ('%s')" % error_of(r), r.status_code == 400)
check("review_days=1000 gives 400", client.get("/api/reorder?review_days=1000").status_code == 400)
check("review_days=abc gives 400", client.get("/api/reorder?review_days=abc").status_code == 400)
check("service_z=-1 gives 400", client.get("/api/reorder?service_z=-1").status_code == 400)
check("service_z=5 gives 400", client.get("/api/reorder?service_z=5").status_code == 400)
check("priority=URGENT gives 400", client.get("/api/reorder?priority=URGENT").status_code == 400)

print()
print("--- Purchase orders by supplier ---")
r = client.get("/api/reorder/orders")
orders = data_of(r)
check("GET orders returns 200 (%d suppliers)" % len(orders), r.status_code == 200 and len(orders) > 0)
check("orders cover every medicine that needs ordering",
      sum(g["total_items"] for g in orders) == summary["needs_reorder"])
check("supplier totals add up to the summary total",
      abs(sum(g["total_cost"] for g in orders) - summary["total_cost"]) < 0.05)
check("each supplier's cost equals the sum of its items",
      all(abs(g["total_cost"] - sum(i["estimated_cost"] for i in g["items"])) < 0.05 for g in orders))
check("suppliers sorted by urgency",
      all(PRIORITY_ORDER[orders[i]["most_urgent"]] <= PRIORITY_ORDER[orders[i + 1]["most_urgent"]]
          for i in range(len(orders) - 1)))
check("orders with invalid service_z give 400", client.get("/api/reorder/orders?service_z=9").status_code == 400)

print()
print("--- One medicine (calculation steps) ---")
mid = by_name["Paracetamol"]["medicine_id"]
r = client.get("/api/reorder/%d" % mid)
one = data_of(r)
check("GET one medicine returns 200 with %d calculation steps" % len(one.get("calculation", [])),
      r.status_code == 200 and one["name"] == "Paracetamol" and len(one["calculation"]) >= 5)
for line in one["calculation"]:
    print("        " + line)
check("detail with review_days=60 works",
      client.get("/api/reorder/%d?review_days=60" % mid).status_code == 200)
check("unknown medicine gives 404", client.get("/api/reorder/99999").status_code == 404)
check("detail with invalid service_z gives 400", client.get("/api/reorder/%d?service_z=-2" % mid).status_code == 400)

print("\nTest finished. This test did not change any data.")