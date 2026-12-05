"""
services/expiry_service.py
Business logic for Module 4 (first half): Expiry Monitoring.

Algorithms implemented here
  * Expiry windows      : batches that expire within 30, 60 and 90 days, plus
                          batches that have already expired.
  * FEFO queue          : batches of a medicine in the order they will be sold
                          (First Expiry, First Out).
  * Expiry Risk Detection (batch dates + stock quantities + forecast demand):
      Every batch is checked against the demand expected before it expires.
      Demand is consumed in FEFO order, so a batch only gets the demand that
      earlier-expiring batches did not use.

          demand available = daily demand x days to expiry - units sold by
                             earlier-expiring batches
          expected sales   = min(batch quantity, demand available)
          units at risk    = batch quantity - expected sales
          risk %           = units at risk / batch quantity x 100

      Levels: EXPIRED (already expired), HIGH (50% or more at risk),
      MEDIUM (20% or more), LOW (some units at risk), SAFE (all will sell).

The daily demand is the combined forecast (moving average + linear regression)
from forecasting_service, averaged over the next 30 days.

Invalid input raises ValueError with a readable message.
"""

from datetime import datetime

import config
from database import db_session
from services import forecasting_service as forecasting
from services import inventory_service as inventory
from services.inventory_service import _number

WINDOWS = tuple(config.EXPIRY_WINDOWS)      # (30, 60, 90)
HIGH_PCT = 50.0
MEDIUM_PCT = 20.0

LEVEL_ORDER = {"EXPIRED": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "SAFE": 4}

ACTIONS = {
    "EXPIRED": "Remove from shelf and write off",
    "HIGH": "Discount, promote or return to supplier",
    "MEDIUM": "Sell first (FEFO) and consider a promotion",
    "LOW": "Monitor - sell in FEFO order",
    "SAFE": "No action needed",
}


# ---------------------------------------------------------------------------
# Algorithm: Expiry Risk Detection (pure function, easy to test by hand)
# ---------------------------------------------------------------------------
def _risk_level(at_risk_units, at_risk_pct):
    if at_risk_units <= 0:
        return "SAFE"
    if at_risk_pct >= HIGH_PCT:
        return "HIGH"
    if at_risk_pct >= MEDIUM_PCT:
        return "MEDIUM"
    return "LOW"


def assess_fefo_batches(batches, daily_rate):
    """
    Expiry risk of every batch of ONE medicine.

    batches    : list of dicts with at least 'quantity' and 'days_to_expiry'
                 ('batch_id' is optional and only used to break ties)
    daily_rate : expected units sold per day

    Batches are processed in FEFO order (earliest expiry first). Each batch
    receives the demand left over after earlier batches took their share.
    Already-expired batches (days_to_expiry < 0) sell nothing and are
    marked EXPIRED with all of their units at risk.

    Returns copies of the batches in FEFO order with these extra fields:
    fefo_rank, consumed_before, expected_sales, at_risk_units,
    at_risk_pct, risk_level.
    """
    rate = max(float(daily_rate), 0.0)
    ordered = sorted(batches, key=lambda b: (b["days_to_expiry"], b.get("batch_id", 0)))

    results = []
    consumed = 0.0          # units expected to be sold by earlier batches
    rank = 0
    for batch in ordered:
        qty = int(batch["quantity"])
        days = batch["days_to_expiry"]
        row = dict(batch)

        if days < 0:
            row.update(
                fefo_rank=None, consumed_before=0.0, expected_sales=0.0,
                at_risk_units=qty, at_risk_pct=100.0 if qty else 0.0,
                risk_level="EXPIRED",
            )
        else:
            rank += 1
            available = max(0.0, rate * days - consumed)
            sells = min(float(qty), available)
            at_risk = max(0, int(round(qty - sells)))
            pct = round(at_risk / qty * 100.0, 1) if qty else 0.0
            row.update(
                fefo_rank=rank,
                consumed_before=round(consumed, 1),
                expected_sales=round(sells, 1),
                at_risk_units=at_risk,
                at_risk_pct=pct,
                risk_level=_risk_level(at_risk, pct),
            )
            consumed += sells
        results.append(row)
    return results


# ---------------------------------------------------------------------------
# Building the report from the database
# ---------------------------------------------------------------------------
def _daily_rate(matrix, medicine_id):
    """Combined forecast (moving average + regression) averaged over 30 days."""
    values = forecasting._series_for(matrix, medicine_id)
    ma = forecasting.moving_average_forecast(values)
    lr = forecasting.linear_regression_forecast(values, 30)
    return (ma + float(lr["daily"].mean())) / 2.0


def _build_report():
    """One row per batch that still has stock, sorted by risk then expiry date."""
    medicines = {m["medicine_id"]: m for m in inventory.list_medicines()}
    matrix = forecasting._load_sales_matrix(config.HISTORY_DAYS_FOR_FORECAST)

    by_medicine = {}
    for batch in inventory.list_batches():
        if batch["quantity"] > 0:
            by_medicine.setdefault(batch["medicine_id"], []).append(batch)

    rows = []
    for medicine_id, group in by_medicine.items():
        med = medicines.get(medicine_id)
        if med is None:
            continue
        rate = _daily_rate(matrix, medicine_id)
        for row in assess_fefo_batches(group, rate):
            cost = row["purchase_price"] if row["purchase_price"] > 0 else med["unit_price"]
            row["daily_demand"] = round(rate, 2)
            row["unit_cost"] = round(cost, 2)
            row["stock_value"] = round(row["quantity"] * cost, 2)
            row["value_at_risk"] = round(row["at_risk_units"] * cost, 2)
            row["action"] = ACTIONS[row["risk_level"]]
            rows.append(row)

    rows.sort(key=lambda r: (LEVEL_ORDER[r["risk_level"]], r["days_to_expiry"],
                             r["medicine_name"]))
    return rows


def expiry_report(window="", level="", search=""):
    """
    Batches with stock, with expiry risk.

    window : "" (all), "expired", or a number of days (for example 30, 60, 90:
             batches that expire within that many days, not yet expired)
    level  : "" or one of EXPIRED, HIGH, MEDIUM, LOW, SAFE
    search : medicine name, medicine code or batch number
    """
    rows = _build_report()

    window = "" if window is None else str(window).strip().lower()
    if window == "expired":
        rows = [r for r in rows if r["days_to_expiry"] < 0]
    elif window:
        days = int(_number(window, "Window", 1, whole=True))
        if days > 365:
            raise ValueError("Window cannot be more than 365 days.")
        rows = [r for r in rows if 0 <= r["days_to_expiry"] <= days]

    level = (level or "").strip().upper()
    if level:
        if level not in LEVEL_ORDER:
            raise ValueError("Risk level must be one of: %s." % ", ".join(LEVEL_ORDER))
        rows = [r for r in rows if r["risk_level"] == level]

    search = (search or "").strip().lower()
    if search:
        rows = [r for r in rows
                if search in r["medicine_name"].lower()
                or search in r["medicine_code"].lower()
                or search in r["batch_number"].lower()]
    return rows


def _bucket(rows):
    return {
        "batches": len(rows),
        "medicines": len({r["medicine_id"] for r in rows}),
        "units": sum(r["quantity"] for r in rows),
        "value": round(sum(r["stock_value"] for r in rows), 2),
    }


def expiry_summary():
    """Headline numbers for the expiry page and the dashboard."""
    rows = _build_report()
    live = [r for r in rows if r["days_to_expiry"] >= 0]

    windows = {"expired": _bucket([r for r in rows if r["days_to_expiry"] < 0])}
    for w in WINDOWS:
        windows["within_%d" % w] = _bucket([r for r in live if r["days_to_expiry"] <= w])

    counts = {level.lower(): 0 for level in LEVEL_ORDER}
    for r in rows:
        counts[r["risk_level"].lower()] += 1

    return {
        "windows": windows,
        "risk_counts": counts,
        "units_at_risk": sum(r["at_risk_units"] for r in live),
        "value_at_risk": round(sum(r["value_at_risk"] for r in live), 2),
        "expired_value": windows["expired"]["value"],
        "total_batches": len(rows),
    }


def fefo_queue(medicine_id):
    """The order in which a medicine's batches will be sold (FEFO)."""
    medicine_id = int(_number(medicine_id, "Medicine", 1, whole=True))
    med = inventory.get_medicine(medicine_id)
    if med is None:
        raise ValueError("Medicine not found.")

    rows = [r for r in _build_report() if r["medicine_id"] == medicine_id]
    queue = sorted((r for r in rows if r["fefo_rank"] is not None),
                   key=lambda r: r["fefo_rank"])
    expired = [r for r in rows if r["fefo_rank"] is None]
    return {
        "medicine_id": medicine_id,
        "medicine_name": med["name"],
        "daily_demand": queue[0]["daily_demand"] if queue else 0.0,
        "queue": queue,
        "expired": expired,
    }


# ---------------------------------------------------------------------------
# Writing off expired stock
# ---------------------------------------------------------------------------
def _write_off(conn, batch, now_text):
    """Set an expired batch to 0 and record an EXPIRED stock movement."""
    result = conn.execute(
        "UPDATE medicine_batches SET quantity = 0 WHERE batch_id = ? AND quantity = ?",
        (batch["batch_id"], batch["quantity"]),
    )
    if result.rowcount != 1:
        raise ValueError("Stock of batch %s changed. Please try again." % batch["batch_number"])
    conn.execute(
        """INSERT INTO stock_movements
           (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
           VALUES (?, ?, 'EXPIRED', ?, ?, 'Expired stock written off', ?)""",
        (batch["medicine_id"], batch["batch_id"], -batch["quantity"],
         batch["batch_number"], now_text),
    )


def write_off_expired(batch_id):
    """Write off the remaining stock of ONE expired batch."""
    batch_id = int(_number(batch_id, "Batch", 1, whole=True))
    now = datetime.now()
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        batch = conn.execute(
            """SELECT batch_id, medicine_id, batch_number, quantity, expiry_date
               FROM medicine_batches WHERE batch_id = ?""",
            (batch_id,),
        ).fetchone()
        if not batch:
            raise ValueError("Batch not found.")
        if batch["expiry_date"] >= now.strftime("%Y-%m-%d"):
            raise ValueError("Only expired batches can be written off.")
        if batch["quantity"] <= 0:
            raise ValueError("This batch has no stock left to write off.")
        _write_off(conn, batch, now.strftime("%Y-%m-%d %H:%M:%S"))
    return {"batch_id": batch_id, "written_off": batch["quantity"]}


def write_off_all_expired():
    """Write off every expired batch that still has stock, in one transaction."""
    now = datetime.now()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        batches = conn.execute(
            """SELECT b.batch_id, b.medicine_id, b.batch_number, b.quantity
               FROM medicine_batches b
               JOIN medicines m ON m.medicine_id = b.medicine_id
               WHERE m.is_active = 1 AND b.quantity > 0
                 AND b.expiry_date < date('now', 'localtime')""",
        ).fetchall()
        for batch in batches:
            _write_off(conn, batch, now_text)
    return {"batches": len(batches), "units": sum(b["quantity"] for b in batches)}