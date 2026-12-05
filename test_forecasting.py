"""
test_forecasting.py
Automatic test for services/forecasting_service.py.
Part 1 checks each algorithm with small numbers you can verify by hand.
Part 2 checks the results on the seeded database (run seed_data.py first).
This test only reads data; it changes nothing.
"""

from datetime import date, timedelta

import numpy as np

from services import forecasting_service as fc


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def raises(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except ValueError:
        return True
    return False


print("--- Part 1: algorithms with hand-checkable numbers ---")

# Moving average
check("moving average of last 7 of [1..8] is 5.0",
      abs(fc.moving_average_forecast([1, 2, 3, 4, 5, 6, 7, 8], 7) - 5.0) < 1e-9)
check("moving average of empty history is 0", fc.moving_average_forecast([], 7) == 0.0)

# Linear regression
line = [2 * i + 1 for i in range(10)]
lr = fc.linear_regression_forecast(line, 3)
check("regression finds slope 2", abs(lr["slope"] - 2) < 1e-6)
check("regression predicts 23, 25, 27", np.allclose(lr["daily"], [23, 25, 27]))
check("regression R-squared is 1 for a perfect line", abs(lr["r2"] - 1) < 1e-6)

falling = fc.linear_regression_forecast([10 - i for i in range(10)], 5)
check("negative predictions are clipped to 0",
      (falling["daily"] >= 0).all() and falling["daily"][-1] == 0)

flat = fc.linear_regression_forecast([5] * 10, 4)
check("flat demand gives flat forecast of 5 and slope 0",
      np.allclose(flat["daily"], 5) and abs(flat["slope"]) < 1e-9 and flat["r2"] == 0.0)

# Stock-out prediction
check("100 units at 10/day run out on day 10",
      fc.predict_stockout(100, np.full(30, 10.0)) == 10)
check("zero stock with demand means 0 days left",
      fc.predict_stockout(0, np.full(30, 10.0)) == 0)
check("no demand means no stock-out (None)", fc.predict_stockout(50, np.zeros(30)) is None)
check("stock bigger than all forecast demand gives None",
      fc.predict_stockout(1000, np.full(30, 10.0)) is None)

# Risk score
high = fc.shortage_risk_score(2, 5, 300, 20, 0.0, 10.0, 20)
check("stock-out before delivery scores HIGH (%.1f)" % high["score"],
      88 <= high["score"] <= 89 and high["level"] == "HIGH")
safe = fc.shortage_risk_score(None, 5, 0, 500, 0.0, 0.0, 20)
check("no demand and plenty of stock scores 0 / LOW",
      safe["score"] == 0 and safe["level"] == "LOW")
mid = fc.shortage_risk_score(12, 5, 300, 150, 0.0, 10.0, 20)
check("12 days left with lead time 5 scores MEDIUM (%.1f)" % mid["score"],
      abs(mid["score"] - 42.5) < 0.1 and mid["level"] == "MEDIUM")
longer_lead = fc.shortage_risk_score(12, 12, 300, 150, 0.0, 10.0, 20)
check("a longer supplier lead time raises the risk",
      longer_lead["score"] > mid["score"])
rising = fc.shortage_risk_score(40, 5, 300, 400, 0.5, 10.0, 20)
check("rising demand adds the full 10 trend points",
      rising["components"]["trend"] == 10 and rising["score"] == 10)

print()
print("--- Part 2: results on the seeded database ---")

rows = fc.analyze_all()
by_name = {r["name"]: r for r in rows}
check("34 medicines analysed (got %d)" % len(rows), len(rows) == 34)
check("results are sorted from highest to lowest risk",
      all(rows[i]["risk_score"] >= rows[i + 1]["risk_score"] for i in range(len(rows) - 1)))
check("every forecast is cumulative: 7 <= 15 <= 30 days",
      all(0 <= r["forecast_7"] <= r["forecast_15"] <= r["forecast_30"] for r in rows))
check("risk scores stay between 0 and 100",
      all(0 <= r["risk_score"] <= 100 for r in rows))

para = by_name["Paracetamol"]
print("      Paracetamol: stock %d, avg %.1f/day, stock-out in %s days, risk %.1f (%s)" % (
    para["sellable_stock"], para["avg_daily"], para["days_until_stockout"],
    para["risk_score"], para["risk_level"]))
check("Paracetamol: above threshold but forecast warns (threshold missed it)",
      para["comparison"] == "FORECAST_ONLY")
check("Paracetamol stock-out date is in the future",
      para["stockout_date"] is not None and para["stockout_date"] > date.today().strftime("%Y-%m-%d"))
check("Omeprazole is flagged by the forecast", by_name["Omeprazole"]["forecast_alert"])
check("Domperidone is flagged by BOTH methods", by_name["Domperidone"]["comparison"] == "BOTH")
presnisolone = by_name["Prednisolone"]
check("Prednisolone: threshold false alarm (stock lasts, risk %.1f)" % presnisolone["risk_score"],
      presnisolone["comparison"] == "THRESHOLD_ONLY" and presnisolone["risk_level"] == "LOW")
check("Cough Syrup demand trend is detected as rising or stable",
      by_name["Cough Syrup"]["trend"] in ("RISING", "STABLE"))

# Switching methods
ma_rows = {r["name"]: r for r in fc.analyze_all(method="moving_average")}
lr_rows = {r["name"]: r for r in fc.analyze_all(method="linear_regression")}
p_ma, p_lr = ma_rows["Paracetamol"], lr_rows["Paracetamol"]
check("moving-average method: 30-day forecast = daily average x 30",
      abs(p_ma["forecast_30"] - p_ma["ma_daily"] * 30) < 0.5)
check("regression method uses the regression forecast",
      abs(p_lr["forecast_30"] - p_lr["lr_forecast_30"]) < 0.05)
check("combined method is the average of both",
      abs(para["forecast_30"] - (para["ma_forecast_30"] + para["lr_forecast_30"]) / 2) < 0.15)
check("invalid method is rejected", raises(fc.analyze_all, method="magic"))
check("invalid risk level filter is rejected", raises(fc.analyze_all, risk_level_filter="EXTREME"))

high_rows = fc.analyze_all(risk_level_filter="HIGH")
check("HIGH filter returns only HIGH risk (%d medicines)" % len(high_rows),
      len(high_rows) > 0 and all(r["risk_level"] == "HIGH" for r in high_rows))
check("search filter works", [r["name"] for r in fc.analyze_all(search="Paracetamol")] == ["Paracetamol"])

# Chart data for one medicine
detail = fc.analyze_medicine(para["medicine_id"])
yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
tomorrow = (date.today() + timedelta(days=1)).strftime("%Y-%m-%d")
check("history has 90 days and ends yesterday (today excluded)",
      len(detail["history"]["dates"]) == 90 and detail["history"]["dates"][-1] == yesterday)
check("forecast has 30 days and starts tomorrow",
      len(detail["forecast"]["dates"]) == 30 and detail["forecast"]["dates"][0] == tomorrow)
check("chart series all have matching lengths",
      len(detail["history"]["quantities"]) == len(detail["history"]["moving_average"])
      == len(detail["history"]["trend_line"]) == 90
      and len(detail["forecast"]["combined"]) == 30)
check("unknown medicine is rejected", raises(fc.analyze_medicine, 99999))

# Comparison and summaries
cmp_result = fc.threshold_vs_forecast()
s = cmp_result["summary"]
print("      Threshold alerts: %d | Forecast alerts: %d | Missed by threshold: %d | False alarms: %d" % (
    s["threshold_alerts"], s["forecast_alerts"], s["missed_by_threshold"], s["false_alarms"]))
check("comparison groups add up to 34",
      s["both"] + s["missed_by_threshold"] + s["false_alarms"] + s["safe"] == 34)
check("forecasting finds shortages the threshold method misses", s["missed_by_threshold"] >= 2)
check("threshold method produces at least one false alarm", s["false_alarms"] >= 1)

summary = fc.risk_summary(rows)
check("risk summary adds up to 34: %d high, %d medium, %d low" % (
    summary["high"], summary["medium"], summary["low"]),
      summary["high"] + summary["medium"] + summary["low"] == 34)

ranking = fc.movement_ranking(days=30, top=5)
fast_names = [r["name"] for r in ranking["fast"]]
slow_names = [r["name"] for r in ranking["slow"]]
print("      Fast movers:", ", ".join(fast_names))
print("      Slow movers:", ", ".join(slow_names))
check("fast movers are sorted by units sold",
      all(ranking["fast"][i]["units"] >= ranking["fast"][i + 1]["units"] for i in range(4)))
check("slow movers are sorted by fewest units",
      all(ranking["slow"][i]["units"] <= ranking["slow"][i + 1]["units"] for i in range(4)))
check("Paracetamol is a fast mover", "Paracetamol" in fast_names)
check("Warfarin or Prednisolone is a slow mover",
      "Warfarin" in slow_names or "Prednisolone" in slow_names)

print("\nTest finished. This test did not change any data.")