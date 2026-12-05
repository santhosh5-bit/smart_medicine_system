"""
test_dashboard_routes.py
Tests routes/dashboard_routes.py with Flask's test client (no server needed).
This test only reads data; it changes nothing.
"""

from datetime import date

from flask import Flask

import database
from routes.dashboard_routes import dashboard_bp
from services import billing_service as billing
from services import inventory_service as inv

app = Flask(__name__)
app.register_blueprint(dashboard_bp)
client = app.test_client()


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


print("--- Dashboard ---")
r = client.get("/api/dashboard")
d = data_of(r)
c = d["cards"]
check("GET /api/dashboard returns 200", r.status_code == 200 and r.get_json()["success"])
check("all main sections are present",
      all(k in d for k in ("cards", "risk_summary", "comparison", "top_risk", "fast_moving",
                           "slow_moving", "recent_bills", "alerts", "demand_chart",
                           "sales_trend", "stock_by_category")))
check("34 medicines (got %d)" % c["total_medicines"], c["total_medicines"] == 34)
check("total quantity matches inventory: %d units" % c["total_quantity"],
      c["total_quantity"] == inv.inventory_summary()["total_quantity"])
sales = billing.sales_summary()
check("today's and monthly sales match billing (Rs. %.2f / Rs. %.2f)" % (c["today_sales"], c["month_sales"]),
      c["today_sales"] == sales["today_sales"] and c["month_sales"] == sales["month_sales"])
check("expiring medicines 30/60/90: %d / %d / %d" % (c["expiring_30"], c["expiring_60"], c["expiring_90"]),
      c["expiring_30"] <= c["expiring_60"] <= c["expiring_90"])
check("low stock %d, predicted shortages %d, reorder needed %d" % (
    c["low_stock"], c["predicted_shortages"], c["reorder_needed"]),
      c["low_stock"] >= 3 and c["predicted_shortages"] >= 2 and c["reorder_needed"] >= 2)
check("risk summary adds up to 34",
      d["risk_summary"]["high"] + d["risk_summary"]["medium"] + d["risk_summary"]["low"] == 34)
check("threshold vs forecast counts are present",
      d["comparison"]["missed_by_threshold"] >= 2 and d["comparison"]["false_alarms"] >= 1)
check("top 5 risk list, 5 fast movers, 5 slow movers",
      len(d["top_risk"]) == 5 and len(d["fast_moving"]) == 5 and len(d["slow_moving"]) == 5)
check("recent bills: at most 8, newest first",
      0 < len(d["recent_bills"]) <= 8
      and all(d["recent_bills"][i]["created_at"] >= d["recent_bills"][i + 1]["created_at"]
              for i in range(len(d["recent_bills"]) - 1)))
ch = d["demand_chart"]
check("demand chart: 30 history + 15 forecast days",
      len(ch["dates"]) == len(ch["history"]) == len(ch["forecast"]) == 45)
check("alerts present, each with type, severity, title, message and link",
      len(d["alerts"]["items"]) > 0
      and all(all(a.get(k) for k in ("type", "severity", "title", "message", "link"))
              for a in d["alerts"]["items"]))
check("stock by category adds up to total units",
      sum(x["units"] for x in d["stock_by_category"]) == c["total_quantity"])
print("      %d alerts (%d danger, %d warning)" % (
    d["alerts"]["total"], d["alerts"]["danger"], d["alerts"]["warning"]))

print()
print("--- Sales trend ---")
r = client.get("/api/dashboard/sales-trend")
t = data_of(r)
check("default is 30 days ending today",
      r.status_code == 200 and len(t["dates"]) == 30 and t["dates"][-1] == date.today().strftime("%Y-%m-%d")
      and len(t["revenue"]) == len(t["bills"]) == len(t["units"]) == 30)
check("days=7 gives 7 days", len(data_of(client.get("/api/dashboard/sales-trend?days=7"))["dates"]) == 7)
check("days=90 gives 90 days", len(data_of(client.get("/api/dashboard/sales-trend?days=90"))["dates"]) == 90)
r = client.get("/api/dashboard/sales-trend?days=0")
check("days=0 gives 400 ('%s')" % error_of(r), r.status_code == 400)
check("days=abc gives 400", client.get("/api/dashboard/sales-trend?days=abc").status_code == 400)
check("days=400 gives 400", client.get("/api/dashboard/sales-trend?days=400").status_code == 400)

print()
print("--- Analytics ---")
r = client.get("/api/analytics")
a = data_of(r)
s = a["stats"]
check("GET /api/analytics returns 200 with all sections",
      r.status_code == 200 and all(k in a for k in ("stats", "daily", "weekday", "hourly",
                                                    "categories", "top_medicines", "monthly",
                                                    "stock_by_category")))
db = database.query_one(
    """SELECT COALESCE(SUM(total), 0) AS t, COUNT(*) AS c FROM bills
       WHERE status = 'CONFIRMED' AND date(created_at) BETWEEN ? AND ?""", (a["from"], a["to"]))
check("30-day revenue matches the bills table: Rs. %.2f" % s["revenue"],
      abs(s["revenue"] - db["t"]) < 0.05 and s["bills"] == db["c"])
check("best day found and average bill value correct",
      s["best_day"] is not None and abs(s["avg_bill_value"] - s["revenue"] / s["bills"]) < 0.01)
check("24 hours of data and bills add up", len(a["hourly"]["bills"]) == 24 and sum(a["hourly"]["bills"]) == s["bills"])
check("7 weekdays of data", len(a["weekday"]["labels"]) == 7 and len(a["weekday"]["avg_units"]) == 7)
check("top 10 medicines sorted by revenue",
      len(a["top_medicines"]) == 10
      and all(a["top_medicines"][i]["revenue"] >= a["top_medicines"][i + 1]["revenue"] for i in range(9)))
check("days=7 works", len(data_of(client.get("/api/analytics?days=7"))["daily"]["dates"]) == 7)
check("days=0 gives 400", client.get("/api/analytics?days=0").status_code == 400)
check("days=400 gives 400", client.get("/api/analytics?days=400").status_code == 400)
check("days=abc gives 400", client.get("/api/analytics?days=abc").status_code == 400)

print("\nTest finished. This test did not change any data.")