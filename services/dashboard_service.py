"""
services/dashboard_service.py
Data for the Dashboard page and the Analytics page.

This file calculates nothing new. It reads the results of the other services
so that every number on the screen is consistent:
  * inventory_service   : totals, stock value, categories
  * billing_service     : today's sales, monthly sales, recent bills
  * forecasting_service : risk summary, fast/slow movers, demand forecast
  * expiry_service      : expiring and expired stock
  * reorder_service     : medicines that need ordering

get_dashboard()  -> everything the dashboard shows, in one call
sales_trend()    -> daily revenue, bills and units for the last N days
analytics()      -> charts and statistics for the analytics page
"""

from datetime import date, datetime, timedelta

import numpy as np

import config
from database import query_all, query_one
from services import billing_service as billing
from services import expiry_service as expiry
from services import forecasting_service as forecasting
from services import inventory_service as inventory
from services import reorder_service as reorder

CHART_HISTORY_DAYS = 30        # past days shown on the demand chart
CHART_FORECAST_DAYS = 15       # future days shown on the demand chart
TREND_DAYS = 30                # days of sales shown on the dashboard
MAX_ALERTS = 15
SEVERITY_ORDER = {"danger": 0, "warning": 1, "info": 2}
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _text(day):
    return day.strftime("%Y-%m-%d")


def _range(days):
    """First and last date of a period that ends today."""
    end = date.today()
    return end - timedelta(days=days - 1), end


# ---------------------------------------------------------------------------
# Sales trend
# ---------------------------------------------------------------------------
def sales_trend(days=TREND_DAYS):
    """
    Daily revenue, bill count and units sold for the last `days` days
    (today included). Days without sales show 0. Cancelled bills are excluded.
    """
    days = forecasting._clean_days(days, "Days", TREND_DAYS, maximum=365)
    start, end = _range(days)

    bills = query_all(
        """SELECT date(created_at) AS d, SUM(total) AS revenue, COUNT(*) AS bills
           FROM bills
           WHERE status = 'CONFIRMED' AND date(created_at) BETWEEN ? AND ?
           GROUP BY date(created_at)""",
        (_text(start), _text(end)),
    )
    units = query_all(
        """SELECT sale_date AS d, SUM(quantity) AS units
           FROM sales_history
           WHERE sale_date BETWEEN ? AND ?
           GROUP BY sale_date""",
        (_text(start), _text(end)),
    )
    bill_map = {r["d"]: r for r in bills}
    unit_map = {r["d"]: r["units"] for r in units}

    dates, revenue, bill_counts, unit_counts = [], [], [], []
    for k in range(days):
        d = _text(start + timedelta(days=k))
        dates.append(d)
        revenue.append(round(bill_map[d]["revenue"], 2) if d in bill_map else 0.0)
        bill_counts.append(bill_map[d]["bills"] if d in bill_map else 0)
        unit_counts.append(int(unit_map.get(d, 0)))
    return {"days": days, "dates": dates, "revenue": revenue,
            "bills": bill_counts, "units": unit_counts}


# ---------------------------------------------------------------------------
# Overall demand chart (history + forecast of ALL medicines together)
# ---------------------------------------------------------------------------
def _demand_chart():
    """
    Total units sold per day (last 30 completed days) followed by the combined
    forecast (moving average + linear regression) for the next 15 days,
    added up over every active medicine.
    """
    matrix = forecasting._load_sales_matrix(config.HISTORY_DAYS_FOR_FORECAST)
    history_total = np.zeros(len(matrix.index))
    future_total = np.zeros(CHART_FORECAST_DAYS)

    for med in inventory.list_medicines():
        values = forecasting._series_for(matrix, med["medicine_id"])
        history_total += values
        ma = forecasting.moving_average_forecast(values)
        lr = forecasting.linear_regression_forecast(values, CHART_FORECAST_DAYS)
        future_total += (ma + lr["daily"]) / 2.0

    hist_dates = [d.strftime("%Y-%m-%d") for d in matrix.index][-CHART_HISTORY_DAYS:]
    hist_values = [int(v) for v in history_total][-CHART_HISTORY_DAYS:]

    today = date.today()
    future_dates = [_text(today + timedelta(days=k)) for k in range(1, CHART_FORECAST_DAYS + 1)]
    future_values = [round(float(v), 1) for v in future_total]

    # The forecast line starts at the last real point so the two lines join up
    forecast_line = [None] * len(hist_dates) + future_values
    if hist_values:
        forecast_line[len(hist_dates) - 1] = hist_values[-1]

    return {
        "dates": hist_dates + future_dates,
        "history": hist_values + [None] * len(future_dates),
        "forecast": forecast_line,
        "history_days": len(hist_dates),
        "forecast_days": len(future_dates),
        "history_avg_daily": round(sum(hist_values) / len(hist_values), 1) if hist_values else 0.0,
        "forecast_avg_daily": round(sum(future_values) / len(future_values), 1) if future_values else 0.0,
        "forecast_total": round(sum(future_values), 1),
    }


# ---------------------------------------------------------------------------
# Alerts
# ---------------------------------------------------------------------------
def _build_alerts(reco, exp_rows):
    """
    Alerts for the dashboard, most severe first.
    danger  : out of stock, expired stock on the shelf, stock-out before delivery
    warning : high shortage risk, low stock, batches expiring within 30 days
    """
    alerts = []
    seen = set()          # one stock alert per medicine

    def add(kind, severity, title, message, link):
        alerts.append({"type": kind, "severity": severity, "title": title,
                       "message": message, "link": link})

    # 1. Out of stock
    for r in reco:
        if r["threshold_status"] == "OUT_OF_STOCK":
            seen.add(r["medicine_id"])
            add("out_of_stock", "danger", "%s is out of stock" % r["name"],
                "No sellable units left. Supplier lead time is %d day(s)." % r["lead_time_days"],
                "/reorder")

    # 2. Expired stock still on the shelf
    for r in exp_rows:
        if r["risk_level"] == "EXPIRED":
            add("expired", "danger", "Expired stock: %s" % r["medicine_name"],
                "Batch %s (%d units) expired %d day(s) ago. Remove it and write it off."
                % (r["batch_number"], r["quantity"], abs(r["days_to_expiry"])),
                "/expiry")

    # 3. Will run out before the supplier can deliver
    for r in reco:
        if (r["priority"] == "CRITICAL" and r["medicine_id"] not in seen
                and r["sellable_stock"] > 0):
            seen.add(r["medicine_id"])
            add("shortage", "danger", "%s may run out in %s day(s)" % (r["name"], r["days_until_stockout"]),
                "Supplier needs %d day(s) to deliver. Order %d %s now."
                % (r["lead_time_days"], r["recommended_qty"], r["unit"].lower() + "(s)"),
                "/reorder")

    # 4. High shortage risk
    for r in reco:
        if r["priority"] == "HIGH" and r["medicine_id"] not in seen:
            seen.add(r["medicine_id"])
            add("shortage", "warning", "%s has a high shortage risk" % r["name"],
                "Risk score %.0f. Stock %d, reorder point %d."
                % (r["risk_score"], r["sellable_stock"], r["reorder_point"]),
                "/reorder")

    # 5. Low stock by the simple threshold
    for r in reco:
        if r["threshold_status"] == "LOW_STOCK" and r["medicine_id"] not in seen:
            seen.add(r["medicine_id"])
            add("low_stock", "warning", "%s is low on stock" % r["name"],
                "Stock %d is at or below the reorder level (%d)."
                % (r["sellable_stock"], r["reorder_level"]),
                "/inventory")

    # 6. Batches that expire within 30 days
    for r in exp_rows:
        if 0 <= r["days_to_expiry"] <= 30:
            add("expiring", "warning" if r["at_risk_units"] > 0 else "info",
                "%s expires in %d day(s)" % (r["medicine_name"], r["days_to_expiry"]),
                "Batch %s: %d units, about %d may stay unsold."
                % (r["batch_number"], r["quantity"], r["at_risk_units"]),
                "/expiry")

    alerts.sort(key=lambda a: SEVERITY_ORDER[a["severity"]])   # stable sort
    return {
        "total": len(alerts),
        "danger": sum(1 for a in alerts if a["severity"] == "danger"),
        "warning": sum(1 for a in alerts if a["severity"] == "warning"),
        "items": alerts[:MAX_ALERTS],
    }


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
def get_dashboard():
    """Everything the dashboard page needs, in one dictionary."""
    meds = inventory.list_medicines()
    inv = inventory.inventory_summary()
    rows = forecasting.analyze_all()
    risk = forecasting.risk_summary(rows)
    reco = reorder.recommendations()
    reorder_sum = reorder.reorder_summary(reco)
    exp_sum = expiry.expiry_summary()
    exp_rows = expiry.expiry_report()
    sales = billing.sales_summary()
    ranking = forecasting.movement_ranking(30, 5)

    w = exp_sum["windows"]
    cards = {
        "total_medicines": inv["total_medicines"],
        "total_quantity": inv["total_quantity"],
        "stock_value": inv["stock_value"],
        "low_stock": inv["low_stock"] + inv["out_of_stock"],
        "out_of_stock": inv["out_of_stock"],
        "predicted_shortages": risk["predicted_shortages"],
        "expiring_30": w["within_30"]["medicines"],
        "expiring_60": w["within_60"]["medicines"],
        "expiring_90": w["within_90"]["medicines"],
        "expired_batches": w["expired"]["batches"],
        "expired_value": exp_sum["expired_value"],
        "value_at_risk": exp_sum["value_at_risk"],
        "today_sales": sales["today_sales"],
        "today_bills": sales["today_bills"],
        "month_sales": sales["month_sales"],
        "month_bills": sales["month_bills"],
        "cancelled_today": sales["cancelled_today"],
        "reorder_needed": reorder_sum["needs_reorder"],
        "reorder_cost": reorder_sum["total_cost"],
    }

    comparison = {
        "threshold_alerts": sum(1 for r in rows if r["threshold_alert"]),
        "forecast_alerts": risk["predicted_shortages"],
        "both": sum(1 for r in rows if r["comparison"] == "BOTH"),
        "missed_by_threshold": sum(1 for r in rows if r["comparison"] == "FORECAST_ONLY"),
        "false_alarms": sum(1 for r in rows if r["comparison"] == "THRESHOLD_ONLY"),
    }

    top_risk = [{
        "medicine_id": r["medicine_id"],
        "name": r["name"],
        "sellable_stock": r["sellable_stock"],
        "avg_daily": r["avg_daily"],
        "days_until_stockout": r["days_until_stockout"],
        "stockout_date": r["stockout_date"],
        "risk_score": r["risk_score"],
        "risk_level": r["risk_level"],
    } for r in rows[:5]]

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "cards": cards,
        "risk_summary": risk,
        "comparison": comparison,
        "top_risk": top_risk,
        "fast_moving": ranking["fast"],
        "slow_moving": ranking["slow"],
        "recent_bills": billing.recent_bills(8),
        "alerts": _build_alerts(reco, exp_rows),
        "demand_chart": _demand_chart(),
        "sales_trend": sales_trend(TREND_DAYS),
        "stock_by_category": _stock_by_category(meds),
    }


def _stock_by_category(meds):
    groups = {}
    for m in meds:
        g = groups.setdefault(m["category"], {"category": m["category"],
                                              "medicines": 0, "units": 0, "value": 0.0})
        g["medicines"] += 1
        g["units"] += m["sellable_stock"]
        g["value"] += m["stock_value"]
    result = list(groups.values())
    for g in result:
        g["value"] = round(g["value"], 2)
    result.sort(key=lambda g: (-g["value"], g["category"]))
    return result


# ---------------------------------------------------------------------------
# Analytics page
# ---------------------------------------------------------------------------
def analytics(days=None):
    """Charts and statistics for the last `days` days (default 30)."""
    days = forecasting._clean_days(days, "Days", 30, maximum=365)
    start, end = _range(days)
    s, e = _text(start), _text(end)
    trend = sales_trend(days)

    revenue = round(sum(trend["revenue"]), 2)
    bill_count = sum(trend["bills"])
    units = sum(trend["units"])
    cancelled = query_one(
        """SELECT COUNT(*) AS c FROM bills
           WHERE status = 'CANCELLED' AND date(created_at) BETWEEN ? AND ?""", (s, e))["c"]

    best_day = None
    if bill_count > 0:
        i = max(range(days), key=lambda k: trend["revenue"][k])
        best_day = {"date": trend["dates"][i], "revenue": trend["revenue"][i]}

    # Average units per weekday (today is skipped because it is incomplete)
    totals, counts = [0] * 7, [0] * 7
    for d_text, u in zip(trend["dates"], trend["units"]):
        if d_text == _text(end):
            continue
        weekday = datetime.strptime(d_text, "%Y-%m-%d").weekday()
        totals[weekday] += u
        counts[weekday] += 1
    weekday_avg = [round(t / c, 1) if c else 0.0 for t, c in zip(totals, counts)]

    # Bills and revenue by hour of the day
    hour_rows = query_all(
        """SELECT CAST(strftime('%H', created_at) AS INTEGER) AS hour,
                  COUNT(*) AS bills, SUM(total) AS revenue
           FROM bills
           WHERE status = 'CONFIRMED' AND date(created_at) BETWEEN ? AND ?
           GROUP BY hour""", (s, e))
    hour_map = {r["hour"]: r for r in hour_rows}
    hourly = {
        "hours": list(range(24)),
        "bills": [hour_map[h]["bills"] if h in hour_map else 0 for h in range(24)],
        "revenue": [round(hour_map[h]["revenue"], 2) if h in hour_map else 0.0 for h in range(24)],
    }

    categories = query_all(
        """SELECT m.category AS category, SUM(sh.quantity) AS units, SUM(sh.revenue) AS revenue
           FROM sales_history sh
           JOIN medicines m ON m.medicine_id = sh.medicine_id
           WHERE sh.sale_date BETWEEN ? AND ?
           GROUP BY m.category
           ORDER BY revenue DESC""", (s, e))
    for c in categories:
        c["revenue"] = round(c["revenue"], 2)

    top_medicines = query_all(
        """SELECT m.medicine_id AS medicine_id, m.name AS name,
                  SUM(sh.quantity) AS units, SUM(sh.revenue) AS revenue
           FROM sales_history sh
           JOIN medicines m ON m.medicine_id = sh.medicine_id
           WHERE sh.sale_date BETWEEN ? AND ?
           GROUP BY m.medicine_id
           ORDER BY revenue DESC, m.name
           LIMIT 10""", (s, e))
    for t in top_medicines:
        t["revenue"] = round(t["revenue"], 2)

    monthly = query_all(
        """SELECT strftime('%Y-%m', created_at) AS month,
                  SUM(total) AS revenue, COUNT(*) AS bills
           FROM bills WHERE status = 'CONFIRMED'
           GROUP BY month ORDER BY month""")[-6:]
    for m in monthly:
        m["revenue"] = round(m["revenue"], 2)

    return {
        "days": days,
        "from": s,
        "to": e,
        "stats": {
            "revenue": revenue,
            "bills": bill_count,
            "units": units,
            "cancelled_bills": cancelled,
            "avg_bill_value": round(revenue / bill_count, 2) if bill_count else 0.0,
            "avg_daily_revenue": round(revenue / days, 2),
            "best_day": best_day,
        },
        "daily": trend,
        "weekday": {"labels": WEEKDAYS, "avg_units": weekday_avg},
        "hourly": hourly,
        "categories": categories,
        "top_medicines": top_medicines,
        "monthly": monthly,
        "stock_by_category": _stock_by_category(inventory.list_medicines()),
    }