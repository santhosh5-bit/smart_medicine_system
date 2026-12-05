"""
test_expiry.py
Automatic test for services/expiry_service.py.
Part 1 checks the risk algorithm with numbers you can verify by hand.
Part 2 checks the seeded database.
Part 3 tests write-offs, then restores the data exactly as it was.
"""

import database
from services import expiry_service as ex
from services import inventory_service as inv


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def raises(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except ValueError:
        return True
    return False


def total_stock():
    return database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]


print("--- Part 1: risk algorithm with hand-checkable numbers ---")

# Two batches, demand 10/day: A (100 units, 5 days) and B (100 units, 30 days)
two = ex.assess_fefo_batches([
    {"batch_id": 2, "quantity": 100, "days_to_expiry": 30},
    {"batch_id": 1, "quantity": 100, "days_to_expiry": 5},
], 10)
a, b = two[0], two[1]
check("FEFO order: batch expiring in 5 days comes first", a["batch_id"] == 1 and a["fefo_rank"] == 1)
check("batch A: only 50 of 100 units will sell, 50 at risk (HIGH)",
      a["expected_sales"] == 50 and a["at_risk_units"] == 50 and a["risk_level"] == "HIGH")
check("batch B gets the demand left over (250), sells all 100, SAFE",
      b["consumed_before"] == 50 and b["at_risk_units"] == 0 and b["risk_level"] == "SAFE")

levels = {}
for days in (5, 8, 9, 30):
    levels[days] = ex.assess_fefo_batches([{"quantity": 100, "days_to_expiry": days}], 10)[0]
check("rate 10, 100 units, 8 days -> 20 at risk = MEDIUM",
      levels[8]["at_risk_units"] == 20 and levels[8]["risk_level"] == "MEDIUM")
check("rate 10, 100 units, 9 days -> 10 at risk = LOW",
      levels[9]["at_risk_units"] == 10 and levels[9]["risk_level"] == "LOW")
check("rate 10, 100 units, 30 days -> SAFE", levels[30]["risk_level"] == "SAFE")

dead = ex.assess_fefo_batches([{"quantity": 20, "days_to_expiry": 100}], 0)[0]
check("no demand at all -> 100% at risk (HIGH)",
      dead["at_risk_pct"] == 100.0 and dead["risk_level"] == "HIGH")

mixed = ex.assess_fefo_batches([
    {"batch_id": 1, "quantity": 10, "days_to_expiry": -3},
    {"batch_id": 2, "quantity": 50, "days_to_expiry": 10},
], 10)
check("expired batch is marked EXPIRED with all units at risk",
      mixed[0]["risk_level"] == "EXPIRED" and mixed[0]["at_risk_units"] == 10
      and mixed[0]["fefo_rank"] is None)
check("an expired batch does not use up demand of the next batch",
      mixed[1]["fefo_rank"] == 1 and mixed[1]["consumed_before"] == 0 and mixed[1]["risk_level"] == "SAFE")

print()
print("--- Part 2: results on the seeded database ---")

rows = ex.expiry_report()
check("report has one row per batch with stock (%d rows)" % len(rows),
      len(rows) == len([x for x in inv.list_batches() if x["quantity"] > 0]))
check("all rows have stock above 0", all(r["quantity"] > 0 for r in rows))
check("rows are sorted by risk level",
      all(ex.LEVEL_ORDER[rows[i]["risk_level"]] <= ex.LEVEL_ORDER[rows[i + 1]["risk_level"]]
          for i in range(len(rows) - 1)))
check("units at risk never exceed batch quantity",
      all(0 <= r["at_risk_units"] <= r["quantity"] for r in rows))

# Windows: compare with an independent calculation from the batch list
live = [x for x in inv.list_batches() if x["quantity"] > 0]
summary = ex.expiry_summary()
for w in (30, 60, 90):
    expected = [x for x in live if 0 <= x["days_to_expiry"] <= w]
    got = summary["windows"]["within_%d" % w]
    check("within %d days: %d batches, %d medicines, %d units" % (
        w, got["batches"], got["medicines"], got["units"]),
          got["batches"] == len(expected)
          and got["medicines"] == len({x["medicine_id"] for x in expected})
          and got["units"] == sum(x["quantity"] for x in expected))
    check("expiry_report(window=%d) matches the summary" % w,
          len(ex.expiry_report(window=w)) == got["batches"])

w = summary["windows"]
check("windows are cumulative: 30 <= 60 <= 90",
      w["within_30"]["batches"] <= w["within_60"]["batches"] <= w["within_90"]["batches"])
check("risk counts add up to the number of batches",
      sum(summary["risk_counts"].values()) == summary["total_batches"] == len(rows))

expired_rows = ex.expiry_report(window="expired")
cet = [r for r in expired_rows if r["medicine_name"] == "Cetirizine"]
check("expired Cetirizine batch found: %d units" % (cet[0]["quantity"] if cet else 0),
      len(cet) == 1 and cet[0]["risk_level"] == "EXPIRED" and cet[0]["at_risk_units"] == cet[0]["quantity"])
check("expired value is counted: Rs. %.2f" % summary["expired_value"], summary["expired_value"] > 0)

para_rows = [r for r in rows if r["medicine_name"] == "Paracetamol"]
check("fast seller Paracetamol is SAFE in every batch",
      len(para_rows) > 0 and all(r["risk_level"] == "SAFE" for r in para_rows))

soon = [r for r in ex.expiry_report(window=90) if r["medicine_name"] in ("Ambroxol Syrup", "Ciprofloxacin")]
print("      Soon-to-expire batches:")
for r in soon:
    print("        %-16s %3d units, %2d days left, demand %.1f/day -> %d at risk (%.0f%%, %s)" % (
        r["medicine_name"], r["quantity"], r["days_to_expiry"], r["daily_demand"],
        r["at_risk_units"], r["at_risk_pct"], r["risk_level"]))
check("slow sellers with a near expiry have units at risk",
      len(soon) >= 2 and all(r["at_risk_units"] > 0 for r in soon))

# FEFO queue
queue = ex.fefo_queue(para_rows[0]["medicine_id"])
ranks = [r["fefo_rank"] for r in queue["queue"]]
dates = [r["expiry_date"] for r in queue["queue"]]
check("FEFO queue ranks are 1, 2, 3... in order of expiry date",
      ranks == list(range(1, len(ranks) + 1)) and dates == sorted(dates))
cet_queue = ex.fefo_queue(cet[0]["medicine_id"])
check("expired batch is kept out of the FEFO queue",
      len(cet_queue["expired"]) == 1 and all(r["fefo_rank"] is not None for r in cet_queue["queue"]))

# Filters and validation
high = ex.expiry_report(level="HIGH")
check("level filter returns only HIGH rows (%d)" % len(high), all(r["risk_level"] == "HIGH" for r in high))
check("search filter works", all("para" in r["medicine_name"].lower()
                                  for r in ex.expiry_report(search="para")) and len(ex.expiry_report(search="para")) > 0)
check("invalid window is rejected", raises(ex.expiry_report, window="abc"))
check("window above 365 is rejected", raises(ex.expiry_report, window=400))
check("invalid level is rejected", raises(ex.expiry_report, level="EXTREME"))
check("unknown medicine is rejected", raises(ex.fefo_queue, 99999))

print()
print("--- Part 3: write-offs (data is restored afterwards) ---")

start_total = total_stock()
temp_med = None
try:
    with database.db_session() as conn:
        cur = conn.execute(
            """INSERT INTO medicines (medicine_code, name, category, unit, unit_price)
               VALUES ('TESTEXP', 'Test Expired Drug', 'Test', 'Strip', 10)""")
        temp_med = cur.lastrowid
        cur = conn.execute(
            """INSERT INTO medicine_batches
               (medicine_id, batch_number, manufacture_date, expiry_date, quantity, purchase_price)
               VALUES (?, 'TX-1', '2018-01-01', '2020-01-01', 10, 5)""", (temp_med,))
        temp_batch = cur.lastrowid

    temp_rows = [r for r in ex.expiry_report(window="expired") if r["medicine_id"] == temp_med]
    check("test batch is EXPIRED and Rs. 50 is at risk (10 units x Rs. 5)",
          len(temp_rows) == 1 and temp_rows[0]["risk_level"] == "EXPIRED"
          and temp_rows[0]["value_at_risk"] == 50.0)

    live_batch = next(x for x in inv.list_batches() if x["days_to_expiry"] >= 0 and x["quantity"] > 0)
    check("a batch that has not expired cannot be written off",
          raises(ex.write_off_expired, live_batch["batch_id"]))

    result = ex.write_off_expired(temp_batch)
    qty_after = database.query_one("SELECT quantity FROM medicine_batches WHERE batch_id = ?", (temp_batch,))["quantity"]
    check("write-off removed 10 units", result["written_off"] == 10 and qty_after == 0)
    moves = database.query_one(
        "SELECT COUNT(*) AS c, SUM(quantity) AS q FROM stock_movements WHERE batch_id = ? AND movement_type = 'EXPIRED'",
        (temp_batch,))
    check("one EXPIRED stock movement of -10 was recorded", moves["c"] == 1 and moves["q"] == -10)
    check("writing off the same batch twice is rejected", raises(ex.write_off_expired, temp_batch))
    check("unknown batch is rejected", raises(ex.write_off_expired, 99999))
finally:
    if temp_med is not None:
        with database.db_session() as conn:
            conn.execute("DELETE FROM stock_movements WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicine_batches WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicines WHERE medicine_id = ?", (temp_med,))

# Write off ALL expired stock on the real data, then restore it
real_expired = database.query_all(
    """SELECT batch_id, quantity FROM medicine_batches
       WHERE quantity > 0 AND expiry_date < date('now', 'localtime')""")
max_move = database.query_one("SELECT COALESCE(MAX(movement_id), 0) AS m FROM stock_movements")["m"]
try:
    result = ex.write_off_all_expired()
    check("write_off_all_expired wrote off %d batch(es), %d units" % (result["batches"], result["units"]),
          result["batches"] == len(real_expired) and result["units"] == sum(r["quantity"] for r in real_expired))
    check("no expired stock is left after the write-off", ex.expiry_report(window="expired") == [])
    check("running it again writes off nothing", ex.write_off_all_expired()["batches"] == 0)
finally:
    with database.db_session() as conn:
        for r in real_expired:
            conn.execute("UPDATE medicine_batches SET quantity = ? WHERE batch_id = ?",
                         (r["quantity"], r["batch_id"]))
        conn.execute("DELETE FROM stock_movements WHERE movement_id > ? AND movement_type = 'EXPIRED'",
                     (max_move,))

check("clean-up: total stock identical to the start", total_stock() == start_total)
print("\nTest finished. All test data was removed or restored.")