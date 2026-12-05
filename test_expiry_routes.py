"""
test_expiry_routes.py
Tests routes/expiry_routes.py with Flask's test client (no server needed).
Write-off tests use temporary data, and real stock is restored afterwards.
"""

from flask import Flask

import database
from routes.expiry_routes import expiry_bp

app = Flask(__name__)
app.register_blueprint(expiry_bp)
client = app.test_client()


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


def total_stock():
    return database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")["q"]


start_total = total_stock()

print("--- Expiry list ---")
r = client.get("/api/expiry")
d = data_of(r)
items, summary = d["items"], d["summary"]
batches_with_stock = database.query_one(
    """SELECT COUNT(*) AS c FROM medicine_batches b
       JOIN medicines m ON m.medicine_id = b.medicine_id
       WHERE m.is_active = 1 AND b.quantity > 0""")["c"]
check("GET /api/expiry returns 200 and one row per batch with stock (%d)" % len(items),
      r.status_code == 200 and len(items) == batches_with_stock)
check("every row has risk level, units at risk and an action",
      all(x["risk_level"] and x["action"] and 0 <= x["at_risk_units"] <= x["quantity"] for x in items))
check("summary risk counts add up to the number of batches",
      sum(summary["risk_counts"].values()) == len(items))

w30 = data_of(client.get("/api/expiry?window=30"))["items"]
w90 = data_of(client.get("/api/expiry?window=90"))["items"]
check("window=30 returns only batches expiring in 0-30 days (%d)" % len(w30),
      all(0 <= x["days_to_expiry"] <= 30 for x in w30))
check("window=90 matches the summary (%d batches)" % len(w90),
      len(w90) == summary["windows"]["within_90"]["batches"] and len(w30) <= len(w90))
expired = data_of(client.get("/api/expiry?window=expired"))["items"]
check("window=expired returns only expired batches (%d)" % len(expired),
      len(expired) >= 1 and all(x["days_to_expiry"] < 0 and x["risk_level"] == "EXPIRED" for x in expired))
high = data_of(client.get("/api/expiry?level=HIGH"))["items"]
check("level=HIGH returns only HIGH rows (%d)" % len(high), all(x["risk_level"] == "HIGH" for x in high))
found = data_of(client.get("/api/expiry?search=para"))["items"]
check("search finds Paracetamol batches", len(found) > 0 and all("para" in x["medicine_name"].lower() for x in found))
check("filtered list still carries the full summary",
      data_of(client.get("/api/expiry?window=30"))["summary"]["total_batches"] == len(items))

print()
print("--- Validation ---")
r = client.get("/api/expiry?window=abc")
check("window=abc gives 400 ('%s')" % error_of(r), r.status_code == 400)
check("window=400 gives 400", client.get("/api/expiry?window=400").status_code == 400)
check("window=0 gives 400", client.get("/api/expiry?window=0").status_code == 400)
check("level=EXTREME gives 400", client.get("/api/expiry?level=EXTREME").status_code == 400)

print()
print("--- Summary and FEFO queue ---")
r = client.get("/api/expiry/summary")
s = data_of(r)
check("GET summary returns all four windows",
      r.status_code == 200 and set(s["windows"]) == {"expired", "within_30", "within_60", "within_90"})
check("windows are cumulative: 30 <= 60 <= 90",
      s["windows"]["within_30"]["batches"] <= s["windows"]["within_60"]["batches"]
      <= s["windows"]["within_90"]["batches"])
print("      Within 30/60/90 days: %d / %d / %d batches | Expired: %d | Value at risk: Rs. %.2f" % (
    s["windows"]["within_30"]["batches"], s["windows"]["within_60"]["batches"],
    s["windows"]["within_90"]["batches"], s["windows"]["expired"]["batches"], s["value_at_risk"]))

para_id = found[0]["medicine_id"]
r = client.get("/api/expiry/fefo/%d" % para_id)
q = data_of(r)
ranks = [x["fefo_rank"] for x in q["queue"]]
dates = [x["expiry_date"] for x in q["queue"]]
check("FEFO queue ranks are 1, 2, 3... in expiry-date order",
      r.status_code == 200 and ranks == list(range(1, len(ranks) + 1)) and dates == sorted(dates))
cet_id = expired[0]["medicine_id"]
cq = data_of(client.get("/api/expiry/fefo/%d" % cet_id))
check("expired batch is kept out of the FEFO queue",
      len(cq["expired"]) >= 1 and all(x["fefo_rank"] is not None for x in cq["queue"]))
check("unknown medicine gives 404", client.get("/api/expiry/fefo/99999").status_code == 404)

print()
print("--- Write-off one batch (temporary data) ---")
temp_med = None
try:
    with database.db_session() as conn:
        cur = conn.execute(
            """INSERT INTO medicines (medicine_code, name, category, unit, unit_price)
               VALUES ('TESTEXR', 'Route Test Expired Drug', 'Test', 'Strip', 10)""")
        temp_med = cur.lastrowid
        cur = conn.execute(
            """INSERT INTO medicine_batches
               (medicine_id, batch_number, manufacture_date, expiry_date, quantity, purchase_price)
               VALUES (?, 'RX-1', '2018-01-01', '2020-01-01', 12, 5)""", (temp_med,))
        temp_batch = cur.lastrowid

    live = database.query_one(
        """SELECT batch_id FROM medicine_batches
           WHERE quantity > 0 AND expiry_date >= date('now', 'localtime') LIMIT 1""")["batch_id"]
    r = client.post("/api/expiry/write-off/%d" % live)
    check("writing off a batch that has not expired gives 400 ('%s')" % error_of(r), r.status_code == 400)
    check("unknown batch gives 404", client.post("/api/expiry/write-off/99999").status_code == 404)

    r = client.post("/api/expiry/write-off/%d" % temp_batch)
    qty = database.query_one("SELECT quantity FROM medicine_batches WHERE batch_id = ?", (temp_batch,))["quantity"]
    check("write-off gives 200 and removes 12 units", r.status_code == 200 and data_of(r)["written_off"] == 12 and qty == 0)
    moves = database.query_one(
        "SELECT COUNT(*) AS c, SUM(quantity) AS q FROM stock_movements WHERE batch_id = ? AND movement_type = 'EXPIRED'",
        (temp_batch,))
    check("one EXPIRED stock movement of -12 recorded", moves["c"] == 1 and moves["q"] == -12)
    check("writing off the same batch again gives 400",
          client.post("/api/expiry/write-off/%d" % temp_batch).status_code == 400)
finally:
    if temp_med is not None:
        with database.db_session() as conn:
            conn.execute("DELETE FROM stock_movements WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicine_batches WHERE medicine_id = ?", (temp_med,))
            conn.execute("DELETE FROM medicines WHERE medicine_id = ?", (temp_med,))

print()
print("--- Write off all expired stock (real data, restored afterwards) ---")
real_expired = database.query_all(
    """SELECT batch_id, quantity FROM medicine_batches
       WHERE quantity > 0 AND expiry_date < date('now', 'localtime')""")
max_move = database.query_one("SELECT COALESCE(MAX(movement_id), 0) AS m FROM stock_movements")["m"]
try:
    r = client.post("/api/expiry/write-off-all")
    res = data_of(r)
    check("write-off-all gives 200: %d batch(es), %d units" % (res["batches"], res["units"]),
          r.status_code == 200 and res["batches"] == len(real_expired)
          and res["units"] == sum(x["quantity"] for x in real_expired))
    check("no expired stock is left",
          data_of(client.get("/api/expiry?window=expired"))["items"] == [])
    check("running it again writes off nothing", data_of(client.post("/api/expiry/write-off-all"))["batches"] == 0)
finally:
    with database.db_session() as conn:
        for x in real_expired:
            conn.execute("UPDATE medicine_batches SET quantity = ? WHERE batch_id = ?",
                         (x["quantity"], x["batch_id"]))
        conn.execute("DELETE FROM stock_movements WHERE movement_id > ? AND movement_type = 'EXPIRED'",
                     (max_move,))

check("clean-up: total stock identical to the start", total_stock() == start_total)
left = database.query_one("SELECT COUNT(*) AS c FROM medicines WHERE medicine_code = 'TESTEXR'")["c"]
check("clean-up: temporary medicine removed", left == 0)
print("\nTest finished. All test data was removed or restored.")
