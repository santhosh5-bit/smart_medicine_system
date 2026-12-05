"""
test_reorder.py
Automatic test for services/reorder_service.py.
Part 1 checks the formulas with numbers you can verify by hand.
Part 2 checks the seeded database (read only).
Part 3 checks a medicine with no sales history (temporary data, removed afterwards).
"""

import numpy as np

import database
from services import reorder_service as ro


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def raises(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except ValueError:
        return True
    return False


print("--- Part 1: formulas with hand-checkable numbers ---")

check("safety stock = 1.65 x 4 x sqrt(9) = 19.8 -> 20", ro.safety_stock(4, 9, 1.65) == 20)
check("no variability means no safety stock", ro.safety_stock(0, 9, 1.65) == 0)
check("zero lead time means no safety stock", ro.safety_stock(4, 0, 1.65) == 0)
check("longer lead time gives more safety stock",
      ro.safety_stock(4, 16, 1.65) > ro.safety_stock(4, 4, 1.65))
check("higher service level (Z) gives more safety stock",
      ro.safety_stock(4, 9, 2.33) > ro.safety_stock(4, 9, 1.65))
check("reorder point = 50 + 20 = 70", ro.reorder_point(50, 20) == 70)
check("reorder quantity = 350 + 20 - 40 = 330", ro.reorder_quantity(350, 20, 40) == 330)
check("no order when stock is above the target", ro.reorder_quantity(350, 20, 500) == 0)

plan = ro.plan_item(np.full(40, 10.0), 4, 9, 30, 100, 1.65)
check("demand during lead time = 9 x 10 = 90", plan["demand_during_lead"] == 90)
check("demand over lead + review = 39 x 10 = 390", plan["demand_cover"] == 390)
check("plan: safety 20, reorder point 110", plan["safety_stock"] == 20 and plan["reorder_point"] == 110)
check("plan: order-up-to 410, order 310 when stock is 100",
      plan["order_up_to"] == 410 and plan["quantity"] == 310)
check("plan: order 0 when stock is 500",
      ro.plan_item(np.full(40, 10.0), 4, 9, 30, 500, 1.65)["quantity"] == 0)

print()
print("--- Part 2: results on the seeded database ---")

rows = ro.recommendations()
by_name = {r["name"]: r for r in rows}
summary = ro.reorder_summary(rows)

check("34 medicines analysed (got %d)" % len(rows), len(rows) == 34)
check("sorted by priority, most urgent first",
      all(ro.PRIORITY_ORDER[rows[i]["priority"]] <= ro.PRIORITY_ORDER[rows[i + 1]["priority"]]
          for i in range(len(rows) - 1)))
check("quantity is above 0 only when an order is needed",
      all((r["recommended_qty"] > 0) == r["needs_reorder"] for r in rows))
check("medicines that need no order have priority NONE",
      all((r["priority"] == "NONE") == (not r["needs_reorder"]) for r in rows))
check("order-up-to level is never below the reorder point (forecast items)",
      all(r["order_up_to"] >= r["reorder_point"] >= r["safety_stock"]
          for r in rows if r["basis"] == "FORECAST"))
check("quantity = order-up-to level - stock for every medicine that is ordered",
      all(r["recommended_qty"] == max(0, r["order_up_to"] - r["sellable_stock"])
          for r in rows if r["needs_reorder"] and r["basis"] == "FORECAST"))
check("every order has an order-by date and a delivery date",
      all(r["order_by_date"] and r["expected_delivery"] for r in rows if r["needs_reorder"]))
check("estimated cost = quantity x unit cost",
      all(abs(r["estimated_cost"] - r["recommended_qty"] * r["unit_cost"]) < 0.02 for r in rows))

para = by_name["Paracetamol"]
print("      Paracetamol: stock %d, safety stock %d, reorder point %d, order %d, priority %s" % (
    para["sellable_stock"], para["safety_stock"], para["reorder_point"],
    para["recommended_qty"], para["priority"]))
check("Paracetamol: threshold says IN_STOCK, but the smart method orders",
      para["threshold_status"] == "IN_STOCK" and para["needs_reorder"] and para["recommended_qty"] > 0)

dom = by_name["Domperidone"]
check("Domperidone runs out before delivery: CRITICAL (stock-out in %s days, lead time %d)" % (
    dom["days_until_stockout"], dom["lead_time_days"]), dom["priority"] == "CRITICAL")

pred = by_name["Prednisolone"]
print("      Prednisolone: threshold %s, stock %d, reorder point %d, priority %s" % (
    pred["threshold_status"], pred["sellable_stock"], pred["reorder_point"], pred["priority"]))
check("Prednisolone: threshold false alarm is not a high-priority purchase",
      pred["threshold_status"] != "IN_STOCK" and (not pred["needs_reorder"] or pred["priority"] == "LOW"))

warf = by_name["Warfarin"]
check("Warfarin (90 days of stock) needs no order", not warf["needs_reorder"])

check("summary counts add up: %d need ordering" % summary["needs_reorder"],
      summary["needs_reorder"] == sum(summary["by_priority"][p] for p in ("critical", "high", "medium", "low"))
      and sum(summary["by_priority"].values()) == 34)
check("smart method finds shortages the threshold misses (%d)" % summary["missed_by_threshold"],
      summary["missed_by_threshold"] >= 2)
print("      Needs ordering: %d | Units: %d | Estimated cost: Rs. %.2f | Suppliers: %d" % (
    summary["needs_reorder"], summary["total_units"], summary["total_cost"], summary["suppliers"]))

# Purchase orders grouped by supplier
orders = ro.purchase_orders()
check("purchase orders cover every medicine that needs ordering",
      sum(g["total_items"] for g in orders) == summary["needs_reorder"])
check("supplier totals add up to the summary total",
      abs(sum(g["total_cost"] for g in orders) - summary["total_cost"]) < 0.05)
check("each supplier's cost equals the sum of its items",
      all(abs(g["total_cost"] - sum(i["estimated_cost"] for i in g["items"])) < 0.05 for g in orders))
check("suppliers are sorted by urgency",
      all(ro.PRIORITY_ORDER[orders[i]["most_urgent"]] <= ro.PRIORITY_ORDER[orders[i + 1]["most_urgent"]]
          for i in range(len(orders) - 1)))

# Filters and settings
needed = ro.recommendations(only_needed=True)
check("only_needed returns exactly the medicines to order", len(needed) == summary["needs_reorder"])
crit = ro.recommendations(priority="CRITICAL")
check("priority filter returns only CRITICAL (%d)" % len(crit),
      len(crit) > 0 and all(r["priority"] == "CRITICAL" for r in crit))
check("search filter works", [r["name"] for r in ro.recommendations(search="Paracetamol")] == ["Paracetamol"])

more_safety = ro.recommendations(service_z=2.33)
check("a higher service level (Z = 2.33) never lowers total safety stock",
      sum(r["safety_stock"] for r in more_safety) >= sum(r["safety_stock"] for r in rows))
longer = ro.recommendations(review_days=60)
check("a longer review period (60 days) orders at least as many units",
      sum(r["recommended_qty"] for r in longer) >= sum(r["recommended_qty"] for r in rows))

detail = ro.reorder_detail(para["medicine_id"])
check("reorder_detail explains the calculation in %d steps" % len(detail["calculation"]),
      len(detail["calculation"]) >= 5)
for line in detail["calculation"]:
    print("        " + line)

check("review period 0 is rejected", raises(ro.recommendations, review_days=0))
check("review period 1000 is rejected", raises(ro.recommendations, review_days=1000))
check("negative Z is rejected", raises(ro.recommendations, service_z=-1))
check("Z above 4 is rejected", raises(ro.recommendations, service_z=5))
check("invalid priority is rejected", raises(ro.recommendations, priority="URGENT"))
check("unknown medicine is rejected", raises(ro.reorder_detail, 99999))

print()
print("--- Part 3: medicine with no sales history (temporary data) ---")

temp_med = None
try:
    with database.db_session() as conn:
        cur = conn.execute(
            """INSERT INTO medicines
               (medicine_code, name, category, unit, unit_price, reorder_level)
               VALUES ('TESTRO', 'Test New Medicine', 'Test', 'Strip', 100, 20)""")
        temp_med = cur.lastrowid
        cur = conn.execute(
            """INSERT INTO medicine_batches
               (medicine_id, batch_number, manufacture_date, expiry_date, quantity, purchase_price)
               VALUES (?, 'TR-1', '2026-01-01', '2030-01-01', 5, 60)""", (temp_med,))
        temp_batch = cur.lastrowid

    r = ro.reorder_detail(temp_med)
    check("no history: fixed reorder level is used (basis NO_HISTORY)", r["basis"] == "NO_HISTORY")
    check("stock 5 <= level 20: order up to 2 x 20 = 40, so order 35",
          r["needs_reorder"] and r["recommended_qty"] == 35)
    check("cost uses the real purchase price: 35 x Rs. 60 = Rs. 2100", r["estimated_cost"] == 2100.0)
    check("low stock but not empty is LOW priority", r["priority"] == "LOW")

    with database.db_session() as conn:
        conn.execute("UPDATE medicine_batches SET quantity = 0 WHERE batch_id = ?", (temp_batch,))
    r = [x for x in ro.recommendations() if x["medicine_id"] == temp_med][0]
    check("out of stock with no history is HIGH priority", r["priority"] == "HIGH")

    with database.db_session() as conn:
        conn.execute("UPDATE medicine_batches SET quantity = 100 WHERE batch_id = ?", (temp_batch,))
    r = [x for x in ro.recommendations() if x["medicine_id"] == temp_med][0]
    check("plenty of stock needs no order", not r["needs_reorder"] and r["priority"] == "NONE")
finally:
    if temp_med is not None:
        with database.db_session() as conn:
            conn.execute("DELETE FROM stock_movements WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicine_batches WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicines WHERE medicine_id = ?", (temp_med,))

left = database.query_one("SELECT COUNT(*) AS c FROM medicines WHERE medicine_code = 'TESTRO'")["c"]
check("clean-up: temporary medicine removed", left == 0)
print("\nTest finished. All temporary data was removed.")