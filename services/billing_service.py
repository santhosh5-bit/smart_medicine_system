"""
services/billing_service.py
Business logic for Module 2: Billing and Automatic Stock Update.

Key rules
  * A bill is created inside ONE database transaction. Either everything is
    saved (bill, items, stock deduction, sales history, stock movements) or
    nothing is.
  * FEFO (First Expiry, First Out): stock is always taken from the batch that
    expires first. A request larger than one batch continues into the next one.
  * Expired batches are never sold.
  * Stock is deducted with a guarded UPDATE (quantity >= amount), so stock can
    never go negative, even if two bills are made at the same moment.
  * Cancelling a bill restores stock to the exact batches it was taken from.
    A bill can be cancelled only once, so stock is never restored twice.
  * Cancelled bills lose their sales_history rows, so they never affect
    demand forecasting.

Invalid input raises ValueError with a readable message.
"""

import re
from datetime import datetime

import config
from database import db_session, get_connection, query_all, query_one
from services import inventory_service as inventory
from services.inventory_service import _is_empty, _number, _text


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def _clean_items(items):
    """Validate bill lines and merge repeated medicines into one line."""
    if not isinstance(items, list) or not items:
        raise ValueError("Add at least one medicine to the bill.")

    merged = {}
    for position, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ValueError("Item %d is not valid." % position)
        medicine_id = _number(item.get("medicine_id"), "Medicine (item %d)" % position, 1, whole=True)
        quantity = _number(item.get("quantity"), "Quantity (item %d)" % position, 1, whole=True)
        merged[medicine_id] = merged.get(medicine_id, 0) + quantity
    return list(merged.items())


# ---------------------------------------------------------------------------
# FEFO batch selection
# ---------------------------------------------------------------------------
def _allocate_fefo(conn, medicine_id, medicine_name, quantity):
    """
    FEFO: choose batches in order of earliest expiry (expired batches are
    skipped) until the requested quantity is covered.
    Returns a list like [{batch_id, batch_number, expiry_date, take}, ...].
    """
    batches = conn.execute(
        """SELECT batch_id, batch_number, expiry_date, quantity
           FROM medicine_batches
           WHERE medicine_id = ? AND quantity > 0
             AND expiry_date >= date('now', 'localtime')
           ORDER BY expiry_date, batch_id""",
        (medicine_id,),
    ).fetchall()

    available = sum(b["quantity"] for b in batches)
    if available < quantity:
        raise ValueError(
            "Only %d unit(s) of %s available (%d requested)."
            % (available, medicine_name, quantity)
        )

    allocation = []
    remaining = quantity
    for batch in batches:
        if remaining == 0:
            break
        take = min(batch["quantity"], remaining)
        allocation.append({
            "batch_id": batch["batch_id"],
            "batch_number": batch["batch_number"],
            "expiry_date": batch["expiry_date"],
            "take": take,
        })
        remaining -= take
    return allocation


def preview_fefo(medicine_id, quantity):
    """Show which batches a sale would use, without changing any stock."""
    medicine_id = _number(medicine_id, "Medicine", 1, whole=True)
    quantity = _number(quantity, "Quantity", 1, whole=True)

    conn = get_connection()
    try:
        med = conn.execute(
            "SELECT medicine_id, name, unit_price FROM medicines WHERE medicine_id = ? AND is_active = 1",
            (medicine_id,),
        ).fetchone()
        if not med:
            raise ValueError("Medicine not found.")
        allocation = _allocate_fefo(conn, medicine_id, med["name"], quantity)
    finally:
        conn.close()

    return {
        "medicine_id": med["medicine_id"],
        "medicine_name": med["name"],
        "unit_price": med["unit_price"],
        "quantity": quantity,
        "line_total": round(quantity * med["unit_price"], 2),
        "allocations": allocation,
    }


def search_medicines(search=""):
    """Medicines that can be sold right now (sellable stock above zero)."""
    rows = inventory.list_medicines(search=search)
    result = []
    for m in rows:
        if m["sellable_stock"] > 0:
            result.append({
                "medicine_id": m["medicine_id"],
                "medicine_code": m["medicine_code"],
                "name": m["name"],
                "dosage": m["dosage"],
                "unit": m["unit"],
                "category": m["category"],
                "unit_price": m["unit_price"],
                "sellable_stock": m["sellable_stock"],
                "nearest_expiry": m["nearest_expiry"],
                "status": m["status"],
            })
    return result


# ---------------------------------------------------------------------------
# Create a bill
# ---------------------------------------------------------------------------
def create_bill(data):
    """
    Confirm a bill and update stock automatically.

    data = {
        "customer_name": "...",        (optional, default Walk-in Customer)
        "customer_phone": "...",       (optional)
        "discount": 0,                 (optional, in rupees)
        "items": [{"medicine_id": 1, "quantity": 3}, ...]
    }
    Returns the full saved bill.
    """
    if not isinstance(data, dict):
        raise ValueError("Invalid bill data.")

    customer = _text(data.get("customer_name"), "Customer name", False, 100) or "Walk-in Customer"
    phone = _text(data.get("customer_phone"), "Customer phone", False, 20)
    if phone and len(re.sub(r"\D", "", phone)) < 7:
        raise ValueError("Customer phone must contain at least 7 digits.")

    items = _clean_items(data.get("items"))

    discount = data.get("discount")
    discount = 0.0 if _is_empty(discount) else round(_number(discount, "Discount", 0), 2)

    now = datetime.now()
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")
    today_text = now.strftime("%Y-%m-%d")

    with db_session() as conn:
        # Lock the database for writing right away. Two bills cannot be
        # confirmed at the same time, so stock checks are always accurate.
        conn.execute("BEGIN IMMEDIATE")

        plan = []          # (medicine_id, name, price, quantity, allocation)
        subtotal = 0.0

        for medicine_id, quantity in items:
            med = conn.execute(
                "SELECT medicine_id, name, unit_price FROM medicines WHERE medicine_id = ? AND is_active = 1",
                (medicine_id,),
            ).fetchone()
            if not med:
                raise ValueError("Medicine with id %d was not found." % medicine_id)

            allocation = _allocate_fefo(conn, medicine_id, med["name"], quantity)
            plan.append((medicine_id, med["name"], med["unit_price"], quantity, allocation))
            subtotal += round(quantity * med["unit_price"], 2)

        subtotal = round(subtotal, 2)
        if discount > subtotal:
            raise ValueError("Discount cannot be more than the subtotal (Rs. %.2f)." % subtotal)

        taxable = subtotal - discount
        tax = round(taxable * config.GST_PERCENT / 100, 2)
        total = round(taxable + tax, 2)

        # Next bill number for today: BILL-YYYYMMDD-0001, 0002, ...
        prefix = "BILL-%s-" % now.strftime("%Y%m%d")
        last = conn.execute(
            """SELECT MAX(CAST(SUBSTR(bill_number, ?) AS INTEGER)) AS last
               FROM bills WHERE bill_number LIKE ?""",
            (len(prefix) + 1, prefix + "%"),
        ).fetchone()["last"]
        bill_number = "%s%04d" % (prefix, (last or 0) + 1)

        cur = conn.execute(
            """INSERT INTO bills
               (bill_number, customer_name, customer_phone, subtotal, discount,
                tax, total, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?)""",
            (bill_number, customer, phone or None, subtotal, discount, tax, total, now_text),
        )
        bill_id = cur.lastrowid

        for medicine_id, name, price, quantity, allocation in plan:
            for part in allocation:
                # Guarded deduction: succeeds only if enough stock is still there
                result = conn.execute(
                    """UPDATE medicine_batches SET quantity = quantity - ?
                       WHERE batch_id = ? AND quantity >= ?""",
                    (part["take"], part["batch_id"], part["take"]),
                )
                if result.rowcount != 1:
                    raise ValueError("Stock of %s changed while billing. Please try again." % name)

                conn.execute(
                    """INSERT INTO bill_items
                       (bill_id, medicine_id, batch_id, quantity, unit_price, line_total)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (bill_id, medicine_id, part["batch_id"], part["take"], price,
                     round(part["take"] * price, 2)),
                )
                conn.execute(
                    """INSERT INTO stock_movements
                       (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                       VALUES (?, ?, 'SALE', ?, ?, 'Billing sale', ?)""",
                    (medicine_id, part["batch_id"], -part["take"], bill_number, now_text),
                )

            # One sales_history row per medicine per bill (used for forecasting)
            conn.execute(
                """INSERT INTO sales_history
                   (bill_id, medicine_id, sale_date, sale_timestamp, quantity, revenue)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (bill_id, medicine_id, today_text, now_text, quantity,
                 round(quantity * price, 2)),
            )

    return get_bill(bill_id)


# ---------------------------------------------------------------------------
# Cancel a bill
# ---------------------------------------------------------------------------
def cancel_bill(bill_id):
    """
    Cancel a confirmed bill and put the stock back into the exact batches it
    came from. A bill can only be cancelled once.
    """
    bill_id = _number(bill_id, "Bill", 1, whole=True)
    now_text = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")

        bill = conn.execute(
            "SELECT bill_id, bill_number, status FROM bills WHERE bill_id = ?", (bill_id,)
        ).fetchone()
        if not bill:
            raise ValueError("Bill not found.")
        if bill["status"] == "CANCELLED":
            raise ValueError("Bill %s is already cancelled." % bill["bill_number"])

        # Status change is guarded: only a CONFIRMED bill can become CANCELLED
        result = conn.execute(
            "UPDATE bills SET status = 'CANCELLED', cancelled_at = ? "
            "WHERE bill_id = ? AND status = 'CONFIRMED'",
            (now_text, bill_id),
        )
        if result.rowcount != 1:
            raise ValueError("Bill could not be cancelled.")

        items = conn.execute(
            "SELECT medicine_id, batch_id, quantity FROM bill_items WHERE bill_id = ?",
            (bill_id,),
        ).fetchall()

        for item in items:
            conn.execute(
                "UPDATE medicine_batches SET quantity = quantity + ? WHERE batch_id = ?",
                (item["quantity"], item["batch_id"]),
            )
            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                   VALUES (?, ?, 'CANCEL_RESTORE', ?, ?, 'Bill cancelled - stock restored', ?)""",
                (item["medicine_id"], item["batch_id"], item["quantity"],
                 bill["bill_number"], now_text),
            )

        # Cancelled sales must not influence demand forecasting
        conn.execute("DELETE FROM sales_history WHERE bill_id = ?", (bill_id,))

    return get_bill(bill_id)


# ---------------------------------------------------------------------------
# Reading bills
# ---------------------------------------------------------------------------
def get_bill(bill_id):
    """One bill with all of its items and pharmacy details, or None."""
    bill = query_one("SELECT * FROM bills WHERE bill_id = ?", (bill_id,))
    if not bill:
        return None

    bill["items"] = query_all(
        """SELECT bi.item_id, bi.medicine_id, bi.batch_id, bi.quantity,
                  bi.unit_price, bi.line_total,
                  m.name AS medicine_name, m.medicine_code, m.dosage, m.unit,
                  b.batch_number, b.expiry_date
           FROM bill_items bi
           JOIN medicines m ON m.medicine_id = bi.medicine_id
           JOIN medicine_batches b ON b.batch_id = bi.batch_id
           WHERE bi.bill_id = ?
           ORDER BY bi.item_id""",
        (bill_id,),
    )
    bill["pharmacy"] = {
        "name": config.PHARMACY_NAME,
        "address": config.PHARMACY_ADDRESS,
        "phone": config.PHARMACY_PHONE,
    }
    return bill


def list_bills(search="", status="", date_from="", date_to="", limit=100):
    """List bills (newest first) with optional search, status and date filters."""
    limit = int(_number(limit, "Limit", 1, whole=True))
    limit = min(limit, 500)

    sql = """
        SELECT b.bill_id, b.bill_number, b.customer_name, b.customer_phone,
               b.subtotal, b.discount, b.tax, b.total, b.status,
               b.created_at, b.cancelled_at,
               COUNT(DISTINCT i.medicine_id) AS medicine_count,
               COALESCE(SUM(i.quantity), 0) AS units
        FROM bills b
        LEFT JOIN bill_items i ON i.bill_id = b.bill_id
        WHERE 1 = 1
    """
    params = []

    search = (search or "").strip()
    if search:
        like = "%" + search + "%"
        sql += " AND (b.bill_number LIKE ? OR b.customer_name LIKE ? OR b.customer_phone LIKE ?)"
        params += [like, like, like]

    if status:
        status = status.upper()
        if status not in ("CONFIRMED", "CANCELLED"):
            raise ValueError("Status must be CONFIRMED or CANCELLED.")
        sql += " AND b.status = ?"
        params.append(status)

    for label, value, operator in (("From date", date_from, ">="), ("To date", date_to, "<=")):
        if not _is_empty(value):
            text = str(value).strip()
            try:
                datetime.strptime(text, "%Y-%m-%d")
            except ValueError:
                raise ValueError("%s must be a valid date (YYYY-MM-DD)." % label)
            sql += " AND date(b.created_at) %s ?" % operator
            params.append(text)

    sql += " GROUP BY b.bill_id ORDER BY b.created_at DESC, b.bill_id DESC LIMIT ?"
    params.append(limit)

    return query_all(sql, tuple(params))


def recent_bills(limit=8):
    return list_bills(limit=limit)


def sales_summary():
    """Today's and this month's sales (confirmed bills only)."""
    today = query_one(
        """SELECT COALESCE(SUM(total), 0) AS sales, COUNT(*) AS bills
           FROM bills
           WHERE status = 'CONFIRMED'
             AND date(created_at) = date('now', 'localtime')"""
    )
    month = query_one(
        """SELECT COALESCE(SUM(total), 0) AS sales, COUNT(*) AS bills
           FROM bills
           WHERE status = 'CONFIRMED'
             AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now', 'localtime')"""
    )
    cancelled = query_one(
        """SELECT COUNT(*) AS c FROM bills
           WHERE status = 'CANCELLED'
             AND date(created_at) = date('now', 'localtime')"""
    )
    return {
        "today_sales": round(today["sales"], 2),
        "today_bills": today["bills"],
        "month_sales": round(month["sales"], 2),
        "month_bills": month["bills"],
        "cancelled_today": cancelled["c"],
    }