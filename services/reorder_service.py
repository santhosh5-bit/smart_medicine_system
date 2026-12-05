"""
services/reorder_service.py
Business logic for Module 4 (second half): Intelligent Reorder Recommendation.

Algorithms implemented here
  4. Safety Stock         = Z x (std of daily demand) x sqrt(lead time)
  5. Reorder Point        = demand during lead time + safety stock
  6. Reorder Quantity     = order-up-to level - current stock
                            order-up-to level = demand over (lead time +
                            review period) + safety stock
  7. Priority ranking     : uses the Shortage Risk Score from forecasting_service
                            and the stock-out date compared with supplier lead time

Where the numbers come from
  * Daily demand forecast : combined forecast (moving average + linear regression),
                            the same one used by the forecasting page.
  * Demand variability    : standard deviation of the daily sales history.
  * Lead time             : the medicine's supplier.
  * Z                     : 1.65 = about 95% service level (config.py).
  * Review period         : days of demand to cover after delivery (default 30).

A medicine NEEDS a reorder when its sellable stock is at or below the reorder
point, OR the forecast shortage risk is MEDIUM or HIGH. Expired stock is never
counted as available stock.

Medicines with no sales history cannot be forecast. For them the fixed reorder
level is used instead (order up to twice the reorder level).

Invalid input raises ValueError with a readable message.
"""

import math
from datetime import date, timedelta

import numpy as np

import config
from services import forecasting_service as forecasting
from services import inventory_service as inventory
from services.inventory_service import _is_empty, _number

MAX_SERVICE_Z = 4.0
FALLBACK_COST_RATIO = 0.7      # cost = 70% of selling price if no purchase price is known

PRIORITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "NONE": 4}


# ---------------------------------------------------------------------------
# Formulas (pure functions, easy to verify by hand)
# ---------------------------------------------------------------------------
def _ceil(value):
    """Round up to a whole unit (rounded first to avoid 19.800000000000004 -> 20.0 issues)."""
    return int(math.ceil(round(float(value), 6)))


def safety_stock(demand_std, lead_time, z):
    """Safety stock = Z x demand std x sqrt(lead time), rounded up."""
    if demand_std <= 0 or lead_time <= 0 or z <= 0:
        return 0
    return _ceil(z * demand_std * math.sqrt(lead_time))


def reorder_point(demand_during_lead, safety):
    """Reorder point = demand during the supplier lead time + safety stock."""
    return _ceil(max(float(demand_during_lead), 0.0) + safety)


def reorder_quantity(demand_cover, safety, stock):
    """Order enough to reach (demand over lead + review period + safety stock)."""
    return max(0, _ceil(float(demand_cover) + safety - stock))


def plan_item(daily, demand_std, lead_time, review_days, stock, z):
    """
    Apply all three formulas to one medicine.

    daily       : forecast demand for each future day (at least lead + review days)
    demand_std  : standard deviation of historical daily demand
    """
    daily = np.asarray(daily, dtype=float)
    lead = int(lead_time)
    review = int(review_days)

    demand_lead = float(daily[:lead].sum())
    demand_cover = float(daily[:lead + review].sum())
    safety = safety_stock(demand_std, lead, z)
    rop = reorder_point(demand_lead, safety)
    target = _ceil(demand_cover + safety)
    return {
        "demand_during_lead": demand_lead,
        "demand_cover": demand_cover,
        "safety_stock": safety,
        "reorder_point": rop,
        "order_up_to": target,
        "quantity": reorder_quantity(demand_cover, safety, stock),
    }


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
def _clean_z(value):
    if _is_empty(value):
        return config.DEFAULT_SERVICE_LEVEL_Z
    z = float(_number(value, "Service level Z", 0))
    if z > MAX_SERVICE_Z:
        raise ValueError("Service level Z cannot be more than %g." % MAX_SERVICE_Z)
    return z


def _clean_priority(value):
    wanted = (value or "").strip().upper()
    if wanted and wanted not in PRIORITY_ORDER:
        raise ValueError("Priority must be one of: %s." % ", ".join(PRIORITY_ORDER))
    return wanted


# ---------------------------------------------------------------------------
# Building the recommendations
# ---------------------------------------------------------------------------
def _latest_costs():
    """Most recent purchase price of each medicine (from its newest batch)."""
    latest = {}
    for batch in inventory.list_batches():
        if batch["purchase_price"] <= 0:
            continue
        key = (batch["received_date"] or "", batch["batch_id"])
        current = latest.get(batch["medicine_id"])
        if current is None or key > current[0]:
            latest[batch["medicine_id"]] = (key, batch["purchase_price"])
    return {medicine_id: value[1] for medicine_id, value in latest.items()}


def _build(r, price, matrix, cost_map, review, z, today):
    """Recommendation for ONE medicine, from its forecast row `r`."""
    values = forecasting._series_for(matrix, r["medicine_id"])
    stock = r["sellable_stock"]
    lead = int(r["lead_time_days"])
    horizon = lead + review
    days_out = r["days_until_stockout"]
    has_history = bool(values.sum() > 0)

    reasons = []
    if has_history:
        basis = "FORECAST"
        ma = forecasting.moving_average_forecast(values)
        lr = forecasting.linear_regression_forecast(values, horizon)
        daily = (np.full(horizon, ma) + lr["daily"]) / 2.0
        sigma = float(np.std(values, ddof=1)) if len(values) > 1 else 0.0
        plan = plan_item(daily, sigma, lead, review, stock, z)

        if stock <= plan["reorder_point"]:
            reasons.append("Stock (%d) is at or below the reorder point (%d)"
                           % (stock, plan["reorder_point"]))
        if r["forecast_alert"]:
            reasons.append("Shortage risk is %s (score %.1f)" % (r["risk_level"], r["risk_score"]))
        needs = bool(reasons) and plan["quantity"] > 0
        quantity = plan["quantity"] if needs else 0
    else:
        basis = "NO_HISTORY"
        sigma = 0.0
        target = r["reorder_level"] * 2
        plan = {"demand_during_lead": 0.0, "demand_cover": 0.0, "safety_stock": 0,
                "reorder_point": r["reorder_level"], "order_up_to": target, "quantity": 0}
        needs = stock <= r["reorder_level"]
        quantity = max(1, target - stock) if needs else 0
        if needs:
            reasons.append("No sales history yet: stock (%d) is at or below the fixed "
                           "reorder level (%d)" % (stock, r["reorder_level"]))

    if not needs:
        priority = "NONE"
    elif has_history and days_out is not None and days_out <= lead:
        priority = "CRITICAL"           # will run out before the supplier can deliver
    elif not has_history:
        priority = "HIGH" if stock <= 0 else "LOW"
    elif r["risk_level"] == "HIGH":
        priority = "HIGH"
    elif r["risk_level"] == "MEDIUM":
        priority = "MEDIUM"
    else:
        priority = "LOW"

    unit_cost = cost_map.get(r["medicine_id"], round(price * FALLBACK_COST_RATIO, 2))

    order_by = None
    delivery = None
    if needs:
        wait = max(0, days_out - lead) if days_out is not None else 0
        order_by = (today + timedelta(days=wait)).strftime("%Y-%m-%d")
        delivery = (today + timedelta(days=lead)).strftime("%Y-%m-%d")

    return {
        "medicine_id": r["medicine_id"],
        "medicine_code": r["medicine_code"],
        "name": r["name"],
        "category": r["category"],
        "unit": r["unit"],
        "supplier_name": r["supplier_name"],
        "lead_time_days": lead,
        "sellable_stock": stock,
        "reorder_level": r["reorder_level"],
        "threshold_status": r["threshold_status"],
        "avg_daily": r["avg_daily"],
        "forecast_daily": round(plan["demand_cover"] / horizon, 2) if has_history else 0.0,
        "demand_std": round(sigma, 2),
        "demand_during_lead": round(plan["demand_during_lead"], 1),
        "demand_cover": round(plan["demand_cover"], 1),
        "review_days": review,
        "service_z": z,
        "safety_stock": plan["safety_stock"],
        "reorder_point": plan["reorder_point"],
        "order_up_to": plan["order_up_to"],
        "needs_reorder": needs,
        "recommended_qty": quantity,
        "unit_cost": round(unit_cost, 2),
        "estimated_cost": round(quantity * unit_cost, 2),
        "days_until_stockout": days_out,
        "stockout_date": r["stockout_date"],
        "order_by_date": order_by,
        "expected_delivery": delivery,
        "risk_score": r["risk_score"],
        "risk_level": r["risk_level"],
        "comparison": r["comparison"],
        "priority": priority,
        "reason": "; ".join(reasons) if reasons else "Stock is sufficient",
        "basis": basis,
    }


def recommendations(review_days=None, service_z=None, priority="",
                    only_needed=False, search=""):
    """
    Reorder recommendation for every active medicine, most urgent first.

    review_days : days of demand to cover after delivery (default 30)
    service_z   : Z-score for safety stock (default 1.65 = about 95%)
    priority    : "" or CRITICAL / HIGH / MEDIUM / LOW / NONE
    only_needed : True returns only medicines that must be ordered
    search      : medicine name, code or category
    """
    review = forecasting._clean_days(review_days, "Review period (days)",
                                     config.DEFAULT_REVIEW_PERIOD_DAYS, maximum=180)
    z = _clean_z(service_z)
    wanted = _clean_priority(priority)

    forecast_rows = forecasting.analyze_all(method="combined", search=search)
    prices = {m["medicine_id"]: m["unit_price"] for m in inventory.list_medicines()}
    matrix = forecasting._load_sales_matrix(config.HISTORY_DAYS_FOR_FORECAST)
    cost_map = _latest_costs()
    today = date.today()

    rows = [_build(r, prices.get(r["medicine_id"], 0.0), matrix, cost_map, review, z, today)
            for r in forecast_rows]

    if wanted:
        rows = [r for r in rows if r["priority"] == wanted]
    if only_needed:
        rows = [r for r in rows if r["needs_reorder"]]

    rows.sort(key=lambda r: (PRIORITY_ORDER[r["priority"]], -r["risk_score"], r["name"]))
    return rows


def reorder_summary(rows):
    """Headline numbers, including how the smart method compares with the threshold method."""
    needed = [r for r in rows if r["needs_reorder"]]
    return {
        "total": len(rows),
        "needs_reorder": len(needed),
        "by_priority": {p.lower(): sum(1 for r in rows if r["priority"] == p)
                        for p in PRIORITY_ORDER},
        "total_units": sum(r["recommended_qty"] for r in needed),
        "total_cost": round(sum(r["estimated_cost"] for r in needed), 2),
        "suppliers": len({r["supplier_name"] for r in needed}),
        "threshold_alerts": sum(1 for r in rows if r["threshold_status"] != "IN_STOCK"),
        "missed_by_threshold": sum(1 for r in needed if r["threshold_status"] == "IN_STOCK"),
        "false_alarms_avoided": sum(1 for r in rows
                                    if not r["needs_reorder"] and r["threshold_status"] != "IN_STOCK"),
    }


def purchase_orders(review_days=None, service_z=None):
    """Medicines that must be ordered, grouped by supplier with totals."""
    rows = recommendations(review_days, service_z, only_needed=True)
    groups = {}
    for r in rows:
        name = r["supplier_name"] or "No supplier assigned"
        group = groups.setdefault(name, {
            "supplier_name": name,
            "lead_time_days": r["lead_time_days"],
            "items": [],
        })
        group["items"].append({
            "medicine_id": r["medicine_id"],
            "name": r["name"],
            "unit": r["unit"],
            "sellable_stock": r["sellable_stock"],
            "recommended_qty": r["recommended_qty"],
            "unit_cost": r["unit_cost"],
            "estimated_cost": r["estimated_cost"],
            "priority": r["priority"],
            "order_by_date": r["order_by_date"],
        })

    result = []
    for group in groups.values():
        items = group["items"]
        group["total_items"] = len(items)
        group["total_units"] = sum(i["recommended_qty"] for i in items)
        group["total_cost"] = round(sum(i["estimated_cost"] for i in items), 2)
        group["most_urgent"] = min((i["priority"] for i in items),
                                   key=lambda p: PRIORITY_ORDER[p])
        result.append(group)

    result.sort(key=lambda g: (PRIORITY_ORDER[g["most_urgent"]], -g["total_cost"]))
    return result


def reorder_detail(medicine_id, review_days=None, service_z=None):
    """One recommendation plus the step-by-step calculation (useful to explain the maths)."""
    medicine_id = int(_number(medicine_id, "Medicine", 1, whole=True))
    matches = [r for r in recommendations(review_days, service_z)
               if r["medicine_id"] == medicine_id]
    if not matches:
        raise ValueError("Medicine not found.")
    r = matches[0]

    if r["basis"] == "NO_HISTORY":
        steps = ["No sales history, so the fixed reorder level is used.",
                 "Order-up-to level = 2 x reorder level = %d" % r["order_up_to"],
                 "Recommended quantity = %d - %d (stock), at least 1 = %d"
                 % (r["order_up_to"], r["sellable_stock"], r["recommended_qty"])]
    else:
        lead = r["lead_time_days"]
        steps = [
            "Demand during lead time = forecast demand over %d days = %.1f units"
            % (lead, r["demand_during_lead"]),
            "Safety stock = Z x std x sqrt(lead time) = %.2f x %.2f x sqrt(%d) = %d"
            % (r["service_z"], r["demand_std"], lead, r["safety_stock"]),
            "Reorder point = %.1f + %d = %d"
            % (r["demand_during_lead"], r["safety_stock"], r["reorder_point"]),
            "Order-up-to level = demand over %d days (lead %d + review %d) + safety stock "
            "= %.1f + %d = %d"
            % (lead + r["review_days"], lead, r["review_days"], r["demand_cover"],
               r["safety_stock"], r["order_up_to"]),
            "Current sellable stock = %d, reorder point = %d" % (r["sellable_stock"], r["reorder_point"]),
            "Recommended quantity = %d - %d = %d" % (
                r["order_up_to"], r["sellable_stock"], max(0, r["order_up_to"] - r["sellable_stock"])),
        ]
        if not r["needs_reorder"]:
            steps.append("No order needed now: stock is above the reorder point and risk is LOW.")
    r["calculation"] = steps
    return r