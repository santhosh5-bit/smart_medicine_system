"""
test_forecast_routes.py
Tests routes/forecast_routes.py with Flask's test client (no server needed).
This test only reads data; it changes nothing.
"""

from datetime import date, timedelta

from flask import Flask

from routes.forecast_routes import forecast_bp

app = Flask(__name__)
app.register_blueprint(forecast_bp)
client = app.test_client()


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def data_of(response):
    return response.get_json()["data"]


def error_of(response):
    return response.get_json().get("error", "")


print("--- Forecast table ---")
r = client.get("/api/forecast")
d = data_of(r)
items, summary = d["items"], d["summary"]
by_name = {x["name"]: x for x in items}
check("GET /api/forecast returns 200 and 34 medicines (got %d)" % len(items),
      r.status_code == 200 and len(items) == 34)
check("results are sorted from highest to lowest risk",
      all(items[i]["risk_score"] >= items[i + 1]["risk_score"] for i in range(len(items) - 1)))
check("risk summary adds up: %d high, %d medium, %d low" % (
    summary["high"], summary["medicine"] if False else summary["medium"], summary["low"]),
      summary["high"] + summary["medium"] + summary["low"] == 34 == summary["total"])
check("every row has the 7, 15 and 30 day forecast",
      all(0 <= x["forecast_7"] <= x["forecast_15"] <= x["forecast_30"] for x in items))
check("Paracetamol: threshold missed it, forecast warns",
      by_name["Paracetamol"]["comparison"] == "FORECAST_ONLY"
      and by_name["Paracetamol"]["stockout_date"] is not None)
check("no internal arrays leak into the JSON", all(not k.startswith("_") for k in items[0]))

print()
print("--- Options ---")
ma = {x["name"]: x for x in data_of(client.get("/api/forecast?method=moving_average"))["items"]}
lr = {x["name"]: x for x in data_of(client.get("/api/forecast?method=linear_regression"))["items"]}
p = by_name["Paracetamol"]
check("method=moving_average: 30-day forecast = daily average x 30",
      abs(ma["Paracetamol"]["forecast_30"] - ma["Paracetamol"]["ma_daily"] * 30) < 0.5)
check("method=linear_regression uses the regression forecast",
      abs(lr["Paracetamol"]["forecast_30"] - lr["Paracetamol"]["lr_forecast_30"]) < 0.05)
check("combined is the average of both methods",
      abs(p["forecast_30"] - (p["ma_forecast_30"] + p["lr_forecast_30"]) / 2) < 0.15)

high = data_of(client.get("/api/forecast?risk_level=HIGH"))
check("risk_level=HIGH returns only HIGH rows (%d)" % len(high["items"]),
      len(high["items"]) > 0 and all(x["risk_level"] == "HIGH" for x in high["items"])
      and high["summary"]["total"] == len(high["items"]))
check("search finds Paracetamol only",
      [x["name"] for x in data_of(client.get("/api/forecast?search=Paracetamol"))["items"]] == ["Paracetamol"])
short = data_of(client.get("/api/forecast?history_days=30"))["items"]
check("history_days=30 works (34 medicines)", len(short) == 34)

print()
print("--- Validation ---")
r = client.get("/api/forecast?method=magic")
check("invalid method gives 400 ('%s')" % error_of(r), r.status_code == 400)
check("invalid risk level gives 400", client.get("/api/forecast?risk_level=EXTREME").status_code == 400)
check("history_days=0 gives 400", client.get("/api/forecast?history_days=0").status_code == 400)
check("history_days=abc gives 400", client.get("/api/forecast?history_days=abc").status_code == 400)
check("history_days=400 gives 400", client.get("/api/forecast?history_days=400").status_code == 400)

print()
print("--- One medicine (chart data) ---")
mid = p["medicine_id"]
r = client.get("/api/forecast/%d" % mid)
one = data_of(r)
yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
tomorrow = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
check("GET one medicine returns 200", r.status_code == 200 and one["name"] == "Paracetamol")
check("history has 90 days and ends yesterday",
      len(one["history"]["dates"]) == 90 and one["history"]["dates"][-1] == yesterday)
check("forecast has 30 days and starts tomorrow",
      len(one["forecast"]["dates"]) == 30 and one["forecast"]["dates"][0] == tomorrow)
check("all chart series have matching lengths",
      len(one["history"]["quantities"]) == len(one["history"]["moving_average"])
      == len(one["history"]["trend_line"]) == 90
      and len(one["forecast"]["moving_average"]) == len(one["forecast"]["linear_regression"])
      == len(one["forecast"]["combined"]) == 30)
r = client.get("/api/forecast/%d?method=moving_average&history_days=30" % mid)
check("one medicine with method and 30 history days works",
      r.status_code == 200 and len(data_of(r)["history"]["dates"]) == 30
      and data_of(r)["method"] == "moving_average")
check("unknown medicine gives 404", client.get("/api/forecast/99999").status_code == 404)
check("one medicine with invalid method gives 400",
      client.get("/api/forecast/%d?method=magic" % mid).status_code == 400)

print()
print("--- Threshold vs forecast ---")
r = client.get("/api/forecast/comparison")
c = data_of(r)
s = c["summary"]
print("      Threshold alerts: %d | Forecast alerts: %d | Missed by threshold: %d | False alarms: %d" % (
    s["threshold_alerts"], s["forecast_alerts"], s["missed_by_threshold"], s["false_alarms"]))
check("GET comparison returns 200 with all four groups",
      r.status_code == 200 and set(c["groups"]) == {"BOTH", "FORECAST_ONLY", "THRESHOLD_ONLY", "NONE"})
check("groups add up to 34", s["both"] + s["missed_by_threshold"] + s["false_alarms"] + s["safe"] == 34)
check("forecasting finds shortages the threshold misses (%d)" % s["missed_by_threshold"],
      s["missed_by_threshold"] >= 2)
check("threshold false alarm found (%d)" % s["false_alarms"], s["false_alarms"] >= 1)
check("every group has an explanation", all(c["explanations"][k] for k in c["groups"]))
check("comparison with invalid method gives 400",
      client.get("/api/forecast/comparison?method=magic").status_code == 400)

print()
print("--- Fast and slow movers ---")
r = client.get("/api/forecast/movers")
m = data_of(r)
check("GET movers returns 5 fast and 5 slow",
      r.status_code == 200 and len(m["fast"]) == 5 and len(m["slow"]) == 5 and m["days"] == 30)
check("fast movers sorted by units sold",
      all(m["fast"][i]["units"] >= m["fast"][i + 1]["units"] for i in range(4)))
check("Paracetamol is a fast mover", "Paracetamol" in [x["name"] for x in m["fast"]])
m3 = data_of(client.get("/api/forecast/movers?days=7&top=3"))
check("days=7 and top=3 work", m3["days"] == 7 and len(m3["fast"]) == 3 and len(m3["slow"]) == 3)
check("days=0 gives 400", client.get("/api/forecast/movers?days=0").status_code == 400)
check("top=abc gives 400", client.get("/api/forecast/movers?top=abc").status_code == 400)

print("\nTest finished. This test did not change any data.")