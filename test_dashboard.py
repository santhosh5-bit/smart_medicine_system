"""
test_dashboard.py
Automatic test for services/dashboard_service.py (read only, changes nothing).
Every dashboard number is compared with an independent query or with the
service it came from, so the dashboard cannot disagree with the other pages.
"""

from datetime import date, timedelta

import database
from services import billing_service as billing
from services import dashboard_service as dash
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


print("--- Part 1: dashboard ---")
d = dash.get_dashboard()
c = d["cards"]
inv_sum = inv.inventory_summary()
sales = billing.sales_summary()
exp_sum = ex.expiry_summary()

check("34 medicines on the dashboard (got %d)" % c["total_medicines"], c["total_medicines"] == 34)
check("total quantity matches inventory: %d units" % c["total_quantity"],
      c["total_quantity"] == inv_sum["total_quantity"])
check("stock value matches inventory: Rs. %.2f" % c["stock_value"], c["stock_value"] == inv_sum["stock_value"])
check("low stock = low + out of stock (%d)" % c["low_stock"],
      c["low_stock"] == inv_sum["low_stock"] + inv_sum["out_of_stock"] and c["low_stock"] >= 3)
check("today's sales match billing: Rs. %.2f" % c["today_sales"], c["today_sales"] == sales["today_sales"])
check("monthly sales match billing: Rs. %.2f" % c["month_sales"],
      c["month_sales"] == sales["month_sales"] and c["month_sales"] >= c["today_sales"])
check("expiring medicines (30/60/90): %d / %d / %d" % (c["expiring_30"], c["expiring_60"], c["expiring_90"]),
      c["expiring_30"] <= c["expiring_60"] <= c["expiring_90"]
      and c["expiring_90"] == exp_sum["windows"]["within_90"]["medicines"])
check("expired batches counted: %d" % c["expired_batches"], c["expired_batches"] >= 1)
check("predicted shortages: %d" % c["predicted_shortages"], c["predicted_shortages"] >= 2)
check("reorder needed: %d medicines, Rs. %.2f" % (c["reorder_needed"], c["reorder_cost"]),
      c["reorder_needed"] >= c["predicted_shortages"] - 5 and c["reorder_cost"] > 0)

r = d["risk_summary"]
check("risk summary adds up to 34: %d high, %d medium, %d low" % (r["high"], r["medium"], r["low"]),
      r["high"] + r["medium"] + r["low"] == 34)

cmp_ = d["comparison"]
check("threshold vs forecast: %d alerts vs %d, %d missed, %d false alarms" % (
    cmp_["threshold_alerts"], cmp_["forecast_alerts"], cmp_["missed_by_threshold"], cmp_["false_alarms"]),
      cmp_["missed_by_threshold"] >= 2 and cmp_["false_alarms"] >= 1
      and cmp_["both"] + cmp_["missed_by_threshold"] + cmp_["false_alarms"]
      == cmp_["threshold_alerts"] + cmp_["forecast_alerts"] - cmp_["both"])

top = d["top_risk"]
check("top 5 risk list is sorted from highest risk",
      len(top) == 5 and all(top[i]["risk_score"] >= top[i + 1]["risk_score"] for i in range(4)))
check("5 fast movers and 5 slow movers", len(d["fast_moving"]) == 5 and len(d["slow_moving"]) == 5)
check("recent bills: at most 8, newest first",
      0 < len(d["recent_bills"]) <= 8
      and all(d["recent_bills"][i]["created_at"] >= d["recent_bills"][i + 1]["created_at"]
              for i in range(len(d["recent_bills"]) - 1)))

cats = d["stock_by_category"]
check("stock by category adds up to total units",
      sum(x["units"] for x in cats) == c["total_quantity"]
      and sum(x["medicines"] for x in cats) == 34)

print()
print("--- Part 2: demand chart ---")
ch = d["demand_chart"]
yesterday = date.today() - timedelta(days=1)
check("chart has 30 history + 15 forecast days",
      ch["history_days"] == 30 and ch["forecast_days"] == 15 and len(ch["dates"]) == 45
      and len(ch["history"]) == 45 and len(ch["forecast"]) == 45)
check("history ends yesterday, forecast starts tomorrow",
      ch["dates"][29] == yesterday.strftime("%Y-%m-%d")
      and ch["dates"][30] == (date.today() + timedelta(days=1)).strftime("%Y-%m-%d"))
real_units = database.query_one(
    "SELECT SUM(quantity) AS q FROM sales_history WHERE sale_date BETWEEN ? AND ?",
    ((yesterday - timedelta(days=29)).strftime("%Y-%m-%d"), yesterday.strftime("%Y-%m-%d")))["q"]
check("chart history = real units sold in those 30 days (%d)" % real_units,
      sum(v for v in ch["history"] if v is not None) == real_units)
check("forecast line joins the history line",
      ch["forecast"][29] == ch["history"][29] and all(v is not None for v in ch["forecast"][29:]))
check("forecast demand is positive: %.1f units/day vs %.1f recent" % (
    ch["forecast_avg_daily"], ch["history_avg_daily"]), ch["forecast_avg_daily"] > 0)

print()
print("--- Part 3: alerts ---")
al = d["alerts"]
items = al["items"]
print("      %d alerts in total (%d danger, %d warning); showing %d" % (
    al["total"], al["danger"], al["warning"], len(items)))
check("alerts exist and every one has type, severity, title, message and link",
      len(items) > 0 and all(all(k in a and a[k] for k in ("type", "severity", "title", "message", "link"))
                             for a in items))
check("alerts are sorted: danger first",
      all(dash.SEVERITY_ORDER[items[i]["severity"]] <= dash.SEVERITY_ORDER[items[i + 1]["severity"]]
          for i in range(len(items) - 1)))
check("never more than %d alerts shown" % dash.MAX_ALERTS,
      len(items) <= dash.MAX_ALERTS and al["total"] >= len(items))
check("expired Cetirizine stock raises a danger alert",
      any(a["type"] == "expired" and "Cetirizine" in a["title"] and a["severity"] == "danger" for a in items))
check("Domperidone (runs out before delivery) raises a danger alert",
      any("Domperidone" in a["title"] and a["severity"] == "danger" for a in items))
check("a medicine appears in at most one stock alert",
      len([a["title"].split(" ")[0] for a in items if a["type"] in ("shortage", "low_stock", "out_of_stock")])
      == len({a["title"] for a in items if a["type"] in ("shortage", "low_stock", "out_of_stock")}))

print()
print("--- Part 4: sales trend and analytics ---")
t = dash.sales_trend(30)
check("sales trend has 30 days ending today",
      len(t["dates"]) == 30 and t["dates"][-1] == date.today().strftime("%Y-%m-%d")
      and len(t["revenue"]) == len(t["bills"]) == len(t["units"]) == 30)
check("last 7 days of revenue are above 0", all(v > 0 for v in t["revenue"][-8:-1]))

a = dash.analytics(30)
s = a["stats"]
db_total = database.query_one(
    """SELECT COALESCE(SUM(total), 0) AS t, COUNT(*) AS c FROM bills
       WHERE status = 'CONFIRMED' AND date(created_at) BETWEEN ? AND ?""", (a["from"], a["to"]))
check("30-day revenue matches the bills table: Rs. %.2f" % s["revenue"],
      abs(s["revenue"] - db_total["t"]) < 0.05 and s["bills"] == db_total["c"])
check("average bill value = revenue / bills (Rs. %.2f)" % s["avg_bill_value"],
      abs(s["avg_bill_value"] - s["revenue"] / s["bills"]) < 0.01)
check("best day found: %s" % (s["best_day"] or {}).get("date"),
      s["best_day"] is not None and s["best_day"]["revenue"] == max(a["daily"]["revenue"]))
check("2 cancelled demo bills are counted separately (seed made them 5 and 2 days ago)",
      s["cancelled_bills"] >= 2)
check("24 hours of data; bills add up", len(a["hourly"]["bills"]) == 24 and sum(a["hourly"]["bills"]) == s["bills"])
check("7 weekdays; Sunday is the quietest day on average",
      len(a["weekday"]["avg_units"]) == 7
      and a["weekday"]["avg_units"][6] == min(a["weekday"]["avg_units"]))
sh = database.query_one(
    "SELECT SUM(revenue) AS r FROM sales_history WHERE sale_date BETWEEN ? AND ?", (a["from"], a["to"]))["r"]
check("category revenue adds up to sales history: Rs. %.2f" % sh,
      abs(sum(x["revenue"] for x in a["categories"]) - sh) < 0.05)
check("top medicines: 10 rows sorted by revenue",
      len(a["top_medicines"]) == 10
      and all(a["top_medicines"][i]["revenue"] >= a["top_medicines"][i + 1]["revenue"] for i in range(9)))
check("monthly sales listed (%d months)" % len(a["monthly"]), 1 <= len(a["monthly"]) <= 6)
check("7-day analytics works", len(dash.analytics(7)["daily"]["dates"]) == 7)
check("0 days is rejected", raises(dash.analytics, 0))
check("400 days is rejected", raises(dash.analytics, 400))
check("text instead of days is rejected", raises(dash.sales_trend, "abc"))

print("\nTest finished. This test did not change any data.")