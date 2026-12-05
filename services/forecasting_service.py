"""
services/forecasting_service.py
Business logic for Module 3: Demand Forecasting and Shortage Risk Prediction.

Algorithms implemented here (all real calculations, no fake predictions)
  1. Moving Average forecast      : average of the last N days (N = 7 by default)
  2. Linear Regression forecast   : scikit-learn LinearRegression fitted on daily sales
  3. Combined forecast            : average of the two methods (default)
  4. Stock-out prediction         : day on which cumulative forecast demand
                                    exceeds the sellable stock
  5. Shortage Risk Score (0-100)  : lead time, forecast gap, demand trend and
                                    threshold breach
  6. Threshold vs Forecast        : compares the simple low-stock alert with the
                                    forecasting-based alert

Notes
  * History uses COMPLETED days only (up to yesterday). Today is excluded
    because it is incomplete and would make demand look artificially low.
  * Days with no sales count as 0 units, so quiet days are not ignored.
  * Cancelled bills have no sales_history rows, so they never affect forecasts.
"""

from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

import config
from database import query_all
from services import inventory_service as inventory
from services.inventory_service import _is_empty, _number

HORIZONS = (7, 15, 30)
DEPLETION_HORIZON_DAYS = 180
METHODS = ("moving_average", "linear_regression", "combined")

# Shortage risk score weights (they add up to 100)
W_COVERAGE = 60        # will stock run out before a new order can arrive?
W_GAP = 25             # how much of the next 30 days of demand is NOT covered?
W_TREND = 10           # is demand rising?
W_THRESHOLD = 5        # is stock already at or below the reorder level?
RISK_BUFFER_DAYS = 14  # extra days beyond lead time that still count as risky

TREND_CHANGE_PCT = 10.0     # demand change per 30 days to call a trend
MIN_DAILY_FOR_TREND = 1.0   # below this volume a trend is too noisy to judge


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
def _clean_method(method):
    method = (method or "combined").strip().lower()
    if method not in METHODS:
        raise ValueError("Method must be one of: %s." % ", ".join(METHODS))
    return method


def _clean_days(value, label, default, maximum=365):
    if _is_empty(value):
        return default
    days = _number(value, label, 1, whole=True)
    if days > maximum:
        raise ValueError("%s cannot be more than %d." % (label, maximum))
    return days


# ---------------------------------------------------------------------------
# Loading sales history with pandas
# ---------------------------------------------------------------------------
def _load_sales_matrix(history_days):
    """
    Daily units sold per medicine for the last `history_days` completed days.
    Returns a DataFrame: one row per day, one column per medicine_id.
    Days without sales are filled with 0.
    """
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=history_days - 1)
    index = pd.date_range(start, end, freq="D")

    rows = query_all(
        """SELECT medicine_id, sale_date, SUM(quantity) AS qty
           FROM sales_history
           WHERE sale_date BETWEEN ? AND ?
           GROUP BY medicine_id, sale_date""",
        (start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")),
    )
    if not rows:
        return pd.DataFrame(index=index, dtype=float)

    frame = pd.DataFrame(rows)
    frame["sale_date"] = pd.to_datetime(frame["sale_date"])
    matrix = frame.pivot_table(
        index="sale_date", columns="medicine_id", values="qty", aggfunc="sum"
    )
    return matrix.reindex(index).fillna(0.0)


def _series_for(matrix, medicine_id):
    if medicine_id in matrix.columns:
        return matrix[medicine_id].to_numpy(dtype=float)
    return np.zeros(len(matrix.index))


# ---------------------------------------------------------------------------
# Algorithm 1: Moving Average
# ---------------------------------------------------------------------------
def moving_average_forecast(series, window=None):
    """
    Forecast of daily demand = average of the last `window` days.
    A 7-day window covers one full week, so weekday and weekend effects
    cancel out. The same daily value is used for every future day.
    """
    window = window or config.MOVING_AVERAGE_WINDOW
    values = np.asarray(series, dtype=float)
    if len(values) == 0:
        return 0.0
    window = min(int(window), len(values))
    return float(values[-window:].mean())


# ---------------------------------------------------------------------------
# Algorithm 2: Linear Regression
# ---------------------------------------------------------------------------
def linear_regression_forecast(series, horizon):
    """
    Fit a straight line  demand = slope * day + intercept  to the history
    using scikit-learn, then predict the next `horizon` days.
    Day 0 is the first history day, yesterday is day n-1, today is day n,
    so "tomorrow" (forecast day 1) is day n+1.
    Negative predictions are clipped to 0 because demand cannot be negative.
    Returns daily predictions, slope, intercept, R-squared and fitted values.
    """
    y = np.asarray(series, dtype=float)
    n = len(y)
    horizon = int(horizon)

    if n < 2:
        level = float(y.mean()) if n else 0.0
        return {"daily": np.full(horizon, level), "fitted": y.copy(),
                "slope": 0.0, "intercept": level, "r2": 0.0}

    x = np.arange(n).reshape(-1, 1)
    model = LinearRegression().fit(x, y)
    fitted = model.predict(x)
    r2 = float(model.score(x, y)) if y.std() > 0 else 0.0

    future = np.arange(n + 1, n + horizon + 1).reshape(-1, 1)
    daily = np.clip(model.predict(future), 0.0, None)
    return {
        "daily": daily,
        "fitted": fitted,
        "slope": float(model.coef_[0]),
        "intercept": float(model.intercept_),
        "r2": r2,
    }


# ---------------------------------------------------------------------------
# Stock-out prediction
# ---------------------------------------------------------------------------
def predict_stockout(stock, daily_forecast):
    """
    Number of days until stock is used up.
    Adds the forecast demand day by day; the first day on which the running
    total reaches the stock is the stock-out day.
    Returns None if there is no demand, or stock lasts beyond the forecast period.
    """
    cumulative = np.cumsum(np.asarray(daily_forecast, dtype=float))
    if len(cumulative) == 0 or cumulative[-1] <= 0:
        return None
    if stock <= 0:
        return 0
    reached = np.nonzero(cumulative >= stock)[0]
    if len(reached) == 0:
        return None
    return int(reached[0]) + 1


# ---------------------------------------------------------------------------
# Algorithm: Shortage Risk Score
# ---------------------------------------------------------------------------
def risk_level(score):
    if score >= config.RISK_HIGH:
        return "HIGH"
    if score >= config.RISK_MEDIUM:
        return "MEDIUM"
    return "LOW"


def shortage_risk_score(days_until_stockout, lead_time, forecast_30, stock,
                        slope, avg_daily, reorder_level):
    """
    Shortage risk score from 0 (safe) to 100 (critical), made of 4 parts:

      Coverage  (0-60) : stock-out before the supplier can deliver = 60.
                         Stock-out more than 14 days after delivery = 0.
                         In between it falls in a straight line.
      Gap       (0-25) : share of the next 30 days of forecast demand that the
                         current stock cannot cover.
      Trend     (0-10) : rising demand adds points (full 10 if demand grows
                         by 100% or more over 30 days).
      Threshold (0-5)  : stock already at or below the reorder level.

    Levels: HIGH >= 70, MEDIUM >= 40, otherwise LOW (set in config.py).
    """
    stock = max(float(stock), 0.0)

    if days_until_stockout is None:
        coverage = 0.0
    elif days_until_stockout <= lead_time:
        coverage = float(W_COVERAGE)
    else:
        spare = days_until_stockout - lead_time
        coverage = W_COVERAGE * max(0.0, 1.0 - spare / RISK_BUFFER_DAYS)

    gap = 0.0
    if forecast_30 > 0:
        gap = W_GAP * max(0.0, forecast_30 - stock) / forecast_30

    trend = 0.0
    if avg_daily > 0 and slope > 0:
        trend = W_TREND * min(1.0, slope * 30.0 / avg_daily)

    threshold = float(W_THRESHOLD) if stock <= reorder_level else 0.0

    score = round(coverage + gap + trend + threshold, 1)
    return {
        "score": score,
        "level": risk_level(score),
        "components": {
            "coverage": round(coverage, 1),
            "gap": round(gap, 1),
            "trend": round(trend, 1),
            "threshold": round(threshold, 1),
        },
    }


def _trend_label(avg_daily, slope):
    if avg_daily <= 0:
        return "NO_DEMAND", 0.0
    pct = slope * 30.0 / avg_daily * 100.0
    if avg_daily < MIN_DAILY_FOR_TREND:
        return "STABLE", round(pct, 1)
    if pct >= TREND_CHANGE_PCT:
        return "RISING", round(pct, 1)
    if pct <= -TREND_CHANGE_PCT:
        return "FALLING", round(pct, 1)
    return "STABLE", round(pct, 1)


def _comparison(threshold_alert, forecast_alert):
    if threshold_alert and forecast_alert:
        return "BOTH"
    if forecast_alert:
        return "FORECAST_ONLY"      # threshold method missed this shortage
    if threshold_alert:
        return "THRESHOLD_ONLY"     # threshold method raised a false alarm
    return "NONE"


# ---------------------------------------------------------------------------
# Analysis of one medicine
# ---------------------------------------------------------------------------
def _analyze(med, values, method, today):
    stock = med["sellable_stock"]
    lead = med["lead_time_days"]
    if lead is None:
        lead = config.DEFAULT_LEAD_TIME_DAYS

    avg_daily = float(values.mean()) if len(values) else 0.0
    ma = moving_average_forecast(values)
    lr = linear_regression_forecast(values, DEPLETION_HORIZON_DAYS)

    ma_daily = np.full(DEPLETION_HORIZON_DAYS, ma)
    lr_daily = lr["daily"]
    daily = {
        "moving_average": ma_daily,
        "linear_regression": lr_daily,
        "combined": (ma_daily + lr_daily) / 2.0,
    }[method]

    totals = {h: float(daily[:h].sum()) for h in HORIZONS}
    days_left = predict_stockout(stock, daily)
    stockout_date = None
    if days_left is not None:
        stockout_date = (today + timedelta(days=days_left)).strftime("%Y-%m-%d")

    risk = shortage_risk_score(days_left, lead, totals[30], stock,
                               lr["slope"], avg_daily, med["reorder_level"])
    trend, trend_pct = _trend_label(avg_daily, lr["slope"])

    threshold_alert = med["status"] != "IN_STOCK"
    forecast_alert = risk["score"] >= config.RISK_MEDIUM

    return {
        "medicine_id": med["medicine_id"],
        "medicine_code": med["medicine_code"],
        "name": med["name"],
        "category": med["category"],
        "unit": med["unit"],
        "supplier_name": med["supplier_name"],
        "lead_time_days": lead,
        "sellable_stock": stock,
        "reorder_level": med["reorder_level"],
        "method": method,
        "sales_days": int((values > 0).sum()),
        "avg_daily": round(avg_daily, 2),
        "ma_daily": round(ma, 2),
        "lr_slope": round(lr["slope"], 4),
        "lr_r2": round(lr["r2"], 3),
        "trend": trend,
        "trend_pct_30": trend_pct,
        "forecast_7": round(totals[7], 1),
        "forecast_15": round(totals[15], 1),
        "forecast_30": round(totals[30], 1),
        "ma_forecast_30": round(ma * 30, 1),
        "lr_forecast_30": round(float(lr_daily[:30].sum()), 1),
        "shortfall_30": round(max(0.0, totals[30] - stock), 1),
        "covers_7": stock >= totals[7],
        "covers_15": stock >= totals[15],
        "covers_30": stock >= totals[30],
        "days_until_stockout": days_left,
        "stockout_date": stockout_date,
        "risk_score": risk["score"],
        "risk_level": risk["level"],
        "risk_components": risk["components"],
        "threshold_status": med["status"],
        "threshold_alert": threshold_alert,
        "forecast_alert": forecast_alert,
        "comparison": _comparison(threshold_alert, forecast_alert),
        "_lr": lr,
        "_daily": daily,
        "_ma_daily": ma_daily,
    }


def _public(row):
    """Remove internal arrays so the result can be sent as JSON."""
    return {k: v for k, v in row.items() if not k.startswith("_")}


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------
def analyze_all(method="combined", history_days=None, risk_level_filter="", search=""):
    """
    Forecast, stock-out date and risk score for every active medicine,
    sorted from highest to lowest risk.
    """
    method = _clean_method(method)
    history_days = _clean_days(history_days, "History days",
                               config.HISTORY_DAYS_FOR_FORECAST)
    matrix = _load_sales_matrix(history_days)
    today = date.today()

    rows = []
    for med in inventory.list_medicines(search=search):
        values = _series_for(matrix, med["medicine_id"])
        rows.append(_public(_analyze(med, values, method, today)))

    if risk_level_filter:
        wanted = risk_level_filter.strip().upper()
        if wanted not in ("HIGH", "MEDIUM", "LOW"):
            raise ValueError("Risk level must be HIGH, MEDIUM or LOW.")
        rows = [r for r in rows if r["risk_level"] == wanted]

    rows.sort(key=lambda r: (-r["risk_score"], r["name"]))
    return rows


def analyze_medicine(medicine_id, method="combined", history_days=None):
    """
    Full analysis of one medicine, including chart data:
    history (daily sales, 7-day moving average, regression line) and the
    next 30 days of forecast for each method.
    """
    method = _clean_method(method)
    history_days = _clean_days(history_days, "History days",
                               config.HISTORY_DAYS_FOR_FORECAST)
    medicine_id = int(_number(medicine_id, "Medicine", 1, whole=True))

    med = inventory.get_medicine(medicine_id)
    if med is None:
        raise ValueError("Medicine not found.")

    matrix = _load_sales_matrix(history_days)
    values = _series_for(matrix, medicine_id)
    today = date.today()
    row = _analyze(med, values, method, today)

    rolling = pd.Series(values).rolling(config.MOVING_AVERAGE_WINDOW, min_periods=1).mean()
    future_dates = [(today + timedelta(days=k)).strftime("%Y-%m-%d") for k in range(1, 31)]

    result = _public(row)
    result["history"] = {
        "dates": [d.strftime("%Y-%m-%d") for d in matrix.index],
        "quantities": [int(v) for v in values],
        "moving_average": [round(float(v), 2) for v in rolling],
        "trend_line": [round(float(v), 2) for v in row["_lr"]["fitted"]],
    }
    result["forecast"] = {
        "dates": future_dates,
        "moving_average": [round(float(v), 2) for v in row["_ma_daily"][:30]],
        "linear_regression": [round(float(v), 2) for v in row["_lr"]["daily"][:30]],
        "combined": [round(float((a + b) / 2), 2)
                     for a, b in zip(row["_ma_daily"][:30], row["_lr"]["daily"][:30])],
    }
    return result


def risk_summary(rows):
    """Counts of medicines by risk level (used by the dashboard)."""
    return {
        "high": sum(1 for r in rows if r["risk_level"] == "HIGH"),
        "medium": sum(1 for r in rows if r["risk_level"] == "MEDIUM"),
        "low": sum(1 for r in rows if r["risk_level"] == "LOW"),
        "predicted_shortages": sum(1 for r in rows if r["forecast_alert"]),
        "total": len(rows),
    }


def threshold_vs_forecast(method="combined", history_days=None):
    """
    Compare the simple threshold alert with the forecasting-based alert.

      BOTH            : both methods warn
      FORECAST_ONLY   : stock looks fine to the threshold, but forecasting
                        predicts a shortage (the threshold method MISSED it)
      THRESHOLD_ONLY  : threshold warns, but forecasting shows enough stock
                        (a FALSE ALARM)
      NONE            : both methods say the stock is safe
    """
    rows = analyze_all(method=method, history_days=history_days)
    groups = {"BOTH": [], "FORECAST_ONLY": [], "THRESHOLD_ONLY": [], "NONE": []}
    for r in rows:
        groups[r["comparison"]].append({
            "medicine_id": r["medicine_id"],
            "name": r["name"],
            "sellable_stock": r["sellable_stock"],
            "reorder_level": r["reorder_level"],
            "avg_daily": r["avg_daily"],
            "days_until_stockout": r["days_until_stockout"],
            "lead_time_days": r["lead_time_days"],
            "risk_score": r["risk_score"],
            "risk_level": r["risk_level"],
            "threshold_status": r["threshold_status"],
        })

    return {
        "summary": {
            "total": len(rows),
            "threshold_alerts": sum(1 for r in rows if r["threshold_alert"]),
            "forecast_alerts": sum(1 for r in rows if r["forecast_alert"]),
            "both": len(groups["BOTH"]),
            "missed_by_threshold": len(groups["FORECAST_ONLY"]),
            "false_alarms": len(groups["THRESHOLD_ONLY"]),
            "safe": len(groups["NONE"]),
        },
        "explanations": {
            "BOTH": "Both methods warn: confirmed shortage risk.",
            "FORECAST_ONLY": "Stock is above the threshold, but forecast demand will "
                             "use it up soon. The threshold method misses these.",
            "THRESHOLD_ONLY": "Stock is below the threshold, but demand is so low that "
                              "it will last. The threshold method gives a false alarm.",
            "NONE": "Both methods agree that stock is safe.",
        },
        "groups": groups,
    }


def movement_ranking(days=30, top=5):
    """
    Fast-moving medicines (most units sold) and slow-moving medicines
    (fewest units sold, among those that have stock) over the last `days` days.
    """
    days = _clean_days(days, "Days", 30)
    top = _clean_days(top, "Top", 5, maximum=50)
    matrix = _load_sales_matrix(days)

    rows = []
    for med in inventory.list_medicines():
        mid = med["medicine_id"]
        units = int(round(float(matrix[mid].sum()))) if mid in matrix.columns else 0
        rows.append({
            "medicine_id": mid,
            "name": med["name"],
            "category": med["category"],
            "unit": med["unit"],
            "sellable_stock": med["sellable_stock"],
            "units": units,
            "avg_daily": round(units / days, 2),
        })

    fast = sorted((r for r in rows if r["units"] > 0),
                  key=lambda r: (-r["units"], r["name"]))[:top]
    slow = sorted((r for r in rows if r["sellable_stock"] > 0),
                  key=lambda r: (r["units"], r["name"]))[:top]
    return {"days": days, "fast": fast, "slow": slow}