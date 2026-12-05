"""
services/inventory_service.py
Business logic for Module 1: Medicine Inventory and Batch Management.

Covers medicines, batches and suppliers: add / edit / delete, search and filter,
low-stock identification and input validation. The Flask routes call these
functions and never touch the database directly.

Invalid input raises ValueError with a readable message.
"""

import math
import re
from datetime import date, datetime

import config
from database import db_session, query_all, query_one


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def _text(value, label, required=False, max_len=100):
    text = "" if value is None else str(value).strip()
    if required and not text:
        raise ValueError("%s is required." % label)
    if len(text) > max_len:
        raise ValueError("%s must be at most %d characters." % (label, max_len))
    return text


def _number(value, label, minimum=0, whole=False):
    if isinstance(value, bool) or value is None or str(value).strip() == "":
        raise ValueError("%s is required." % label)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number." % label)
    if not math.isfinite(number):
        raise ValueError("%s must be a valid number." % label)
    if whole:
        if number != int(number):
            raise ValueError("%s must be a whole number." % label)
        number = int(number)
    if number < minimum:
        raise ValueError("%s cannot be less than %g." % (label, minimum))
    return number


def _date(value, label, required=True):
    text = "" if value is None else str(value).strip()
    if not text:
        if required:
            raise ValueError("%s is required." % label)
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise ValueError("%s must be a valid date (YYYY-MM-DD)." % label)
    return text


def _today():
    return date.today().strftime("%Y-%m-%d")


def _is_empty(value):
    return value is None or str(value).strip() == ""


# ---------------------------------------------------------------------------
# Status helpers
# ---------------------------------------------------------------------------
def stock_status(sellable_stock, reorder_level):
    """Threshold-based stock alert: OUT_OF_STOCK, LOW_STOCK or IN_STOCK."""
    if sellable_stock <= 0:
        return "OUT_OF_STOCK"
    if sellable_stock <= reorder_level:
        return "LOW_STOCK"
    return "IN_STOCK"


def expiry_status(days_to_expiry):
    """Classify a batch by days left until expiry."""
    if days_to_expiry < 0:
        return "EXPIRED"
    if days_to_expiry <= 30:
        return "EXPIRING_30"
    if days_to_expiry <= 60:
        return "EXPIRING_60"
    if days_to_expiry <= 90:
        return "EXPIRING_90"
    return "OK"


# ---------------------------------------------------------------------------
# Medicines: reading
# ---------------------------------------------------------------------------
_MEDICINE_SELECT = """
SELECT m.medicine_id, m.medicine_code, m.name, m.category, m.dosage, m.unit,
       m.unit_price, m.reorder_level, m.supplier_id, m.created_at,
       s.name AS supplier_name, s.phone AS supplier_phone,
       s.lead_time_days AS lead_time_days,
       COALESCE(SUM(CASE WHEN b.expiry_date >= date('now', 'localtime')
                         THEN b.quantity ELSE 0 END), 0) AS sellable_stock,
       COALESCE(SUM(CASE WHEN b.expiry_date < date('now', 'localtime')
                         THEN b.quantity ELSE 0 END), 0) AS expired_stock,
       COALESCE(SUM(CASE WHEN b.quantity > 0 THEN 1 ELSE 0 END), 0) AS batch_count,
       MIN(CASE WHEN b.quantity > 0 AND b.expiry_date >= date('now', 'localtime')
                THEN b.expiry_date END) AS nearest_expiry
FROM medicines m
LEFT JOIN suppliers s ON s.supplier_id = m.supplier_id
LEFT JOIN medicine_batches b ON b.medicine_id = m.medicine_id
WHERE m.is_active = 1
"""


def _fetch_medicines(extra_where="", params=()):
    sql = _MEDICINE_SELECT + extra_where + " GROUP BY m.medicine_id ORDER BY m.name"
    rows = query_all(sql, params)
    for row in rows:
        row["total_stock"] = row["sellable_stock"] + row["expired_stock"]
        row["status"] = stock_status(row["sellable_stock"], row["reorder_level"])
        row["stock_value"] = round(row["sellable_stock"] * row["unit_price"], 2)
    return rows


def list_medicines(search="", category="", status="", supplier_id=None):
    """
    List active medicines with their current sellable stock.
    Sellable stock = quantity in batches that have NOT expired.
    Optional filters: search text, category, status, supplier.
    """
    where = ""
    params = []

    search = (search or "").strip()
    if search:
        like = "%" + search + "%"
        where += " AND (m.name LIKE ? OR m.medicine_code LIKE ? OR m.category LIKE ?)"
        params += [like, like, like]

    if category:
        where += " AND m.category = ?"
        params.append(category)

    if not _is_empty(supplier_id):
        where += " AND m.supplier_id = ?"
        params.append(int(supplier_id))

    rows = _fetch_medicines(where, tuple(params))

    if status:
        rows = [r for r in rows if r["status"] == status.upper()]
    return rows


def get_medicine(medicine_id):
    """One medicine with all of its batches, or None if it does not exist."""
    rows = _fetch_medicines(" AND m.medicine_id = ?", (medicine_id,))
    if not rows:
        return None
    medicine = rows[0]
    medicine["batches"] = list_batches(medicine_id)
    return medicine


def get_categories():
    rows = query_all(
        "SELECT DISTINCT category FROM medicines WHERE is_active = 1 ORDER BY category"
    )
    return [r["category"] for r in rows]


def next_medicine_code():
    """Next free code such as MED035."""
    numbers = []
    for row in query_all("SELECT medicine_code FROM medicines"):
        match = re.fullmatch(r"MED(\d+)", row["medicine_code"])
        if match:
            numbers.append(int(match.group(1)))
    return "MED%03d" % (max(numbers, default=0) + 1)


def inventory_summary():
    """Headline numbers for the inventory page."""
    meds = list_medicines()
    return {
        "total_medicines": len(meds),
        "total_quantity": sum(m["sellable_stock"] for m in meds),
        "stock_value": round(sum(m["stock_value"] for m in meds), 2),
        "low_stock": sum(1 for m in meds if m["status"] == "LOW_STOCK"),
        "out_of_stock": sum(1 for m in meds if m["status"] == "OUT_OF_STOCK"),
        "expired_quantity": sum(m["expired_stock"] for m in meds),
    }


# ---------------------------------------------------------------------------
# Medicines: add / edit / delete
# ---------------------------------------------------------------------------
def _require_supplier(conn, supplier_id):
    if supplier_id is None:
        return
    row = conn.execute(
        "SELECT 1 FROM suppliers WHERE supplier_id = ?", (supplier_id,)
    ).fetchone()
    if not row:
        raise ValueError("The selected supplier does not exist.")


def _require_medicine(conn, medicine_id):
    row = conn.execute(
        "SELECT * FROM medicines WHERE medicine_id = ? AND is_active = 1", (medicine_id,)
    ).fetchone()
    if not row:
        raise ValueError("Medicine not found.")
    return row


def _validate_medicine(data):
    unit_price = _number(data.get("unit_price"), "Unit price", 0)
    if unit_price <= 0:
        raise ValueError("Unit price must be greater than 0.")

    reorder = data.get("reorder_level")
    if _is_empty(reorder):
        reorder = config.LOW_STOCK_THRESHOLD
    else:
        reorder = _number(reorder, "Reorder level", 0, whole=True)

    supplier = data.get("supplier_id")
    supplier_id = None if _is_empty(supplier) else _number(supplier, "Supplier", 1, whole=True)

    return {
        "medicine_code": _text(data.get("medicine_code"), "Medicine code", False, 20).upper(),
        "name": _text(data.get("name"), "Medicine name", True, 100),
        "category": _text(data.get("category"), "Category", True, 50),
        "dosage": _text(data.get("dosage"), "Dosage", False, 50),
        "unit": _text(data.get("unit"), "Unit", False, 30) or "Tablet",
        "unit_price": unit_price,
        "reorder_level": reorder,
        "supplier_id": supplier_id,
    }


def add_medicine(data):
    """
    Add a medicine. If batch_number / expiry_date / quantity are supplied,
    an opening batch is created in the same transaction.
    Returns the new medicine_id.
    """
    clean = _validate_medicine(data)

    batch = None
    if any(not _is_empty(data.get(k)) for k in ("batch_number", "expiry_date", "quantity")):
        batch = _validate_batch(data, adding=True)

    with db_session() as conn:
        _require_supplier(conn, clean["supplier_id"])

        code = clean["medicine_code"] or next_medicine_code()
        if conn.execute(
            "SELECT 1 FROM medicines WHERE medicine_code = ?", (code,)
        ).fetchone():
            raise ValueError("Medicine code %s already exists." % code)

        cur = conn.execute(
            """INSERT INTO medicines
               (medicine_code, name, category, dosage, unit, unit_price,
                reorder_level, supplier_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (code, clean["name"], clean["category"], clean["dosage"], clean["unit"],
             clean["unit_price"], clean["reorder_level"], clean["supplier_id"]),
        )
        medicine_id = cur.lastrowid

        if batch:
            _insert_batch(conn, medicine_id, batch)

    return medicine_id


def update_medicine(medicine_id, data):
    """Edit a medicine's details (the medicine code cannot be changed)."""
    clean = _validate_medicine(data)
    with db_session() as conn:
        _require_medicine(conn, medicine_id)
        _require_supplier(conn, clean["supplier_id"])
        conn.execute(
            """UPDATE medicines
               SET name = ?, category = ?, dosage = ?, unit = ?, unit_price = ?,
                   reorder_level = ?, supplier_id = ?
               WHERE medicine_id = ?""",
            (clean["name"], clean["category"], clean["dosage"], clean["unit"],
             clean["unit_price"], clean["reorder_level"], clean["supplier_id"],
             medicine_id),
        )
    return get_medicine(medicine_id)


def delete_medicine(medicine_id):
    """
    Delete a medicine.
    This is a SOFT delete (is_active = 0): the medicine disappears from every
    screen but its bills, sales history and stock movements stay intact, so old
    bills and forecasts are never corrupted.
    """
    with db_session() as conn:
        _require_medicine(conn, medicine_id)
        conn.execute(
            "UPDATE medicines SET is_active = 0 WHERE medicine_id = ?", (medicine_id,)
        )
    return True


# ---------------------------------------------------------------------------
# Batches
# ---------------------------------------------------------------------------
def _validate_batch(data, adding):
    batch_number = _text(data.get("batch_number"), "Batch number", True, 50)
    manufacture = _date(data.get("manufacture_date"), "Manufacture date", required=False)
    expiry = _date(data.get("expiry_date"), "Expiry date", required=True)
    quantity = _number(data.get("quantity"), "Quantity", 0, whole=True)

    purchase = data.get("purchase_price")
    purchase = 0.0 if _is_empty(purchase) else _number(purchase, "Purchase price", 0)

    received = _date(data.get("received_date"), "Received date", required=False) or _today()

    if manufacture and manufacture >= expiry:
        raise ValueError("Expiry date must be after the manufacture date.")
    if adding:
        if quantity < 1:
            raise ValueError("Quantity must be at least 1.")
        if expiry < _today():
            raise ValueError("Cannot add a batch that has already expired.")

    return {
        "batch_number": batch_number,
        "manufacture_date": manufacture,
        "expiry_date": expiry,
        "quantity": quantity,
        "purchase_price": purchase,
        "received_date": received,
    }


def _insert_batch(conn, medicine_id, b):
    if conn.execute(
        "SELECT 1 FROM medicine_batches WHERE medicine_id = ? AND batch_number = ?",
        (medicine_id, b["batch_number"]),
    ).fetchone():
        raise ValueError("Batch %s already exists for this medicine." % b["batch_number"])

    cur = conn.execute(
        """INSERT INTO medicine_batches
           (medicine_id, batch_number, manufacture_date, expiry_date, quantity,
            purchase_price, received_date)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (medicine_id, b["batch_number"], b["manufacture_date"], b["expiry_date"],
         b["quantity"], b["purchase_price"], b["received_date"]),
    )
    batch_id = cur.lastrowid
    conn.execute(
        """INSERT INTO stock_movements
           (medicine_id, batch_id, movement_type, quantity, reference, note)
           VALUES (?, ?, 'PURCHASE', ?, ?, 'Stock received from supplier')""",
        (medicine_id, batch_id, b["quantity"], b["batch_number"]),
    )
    return batch_id


def list_batches(medicine_id=None, search=""):
    """List batches with days left until expiry, earliest expiry first (FEFO order)."""
    sql = """
        SELECT b.batch_id, b.medicine_id, b.batch_number, b.manufacture_date,
               b.expiry_date, b.quantity, b.purchase_price, b.received_date,
               m.name AS medicine_name, m.medicine_code, m.unit,
               CAST(julianday(b.expiry_date) - julianday(date('now', 'localtime'))
                    AS INTEGER) AS days_to_expiry
        FROM medicine_batches b
        JOIN medicines m ON m.medicine_id = b.medicine_id
        WHERE m.is_active = 1
    """
    params = []
    if not _is_empty(medicine_id):
        sql += " AND b.medicine_id = ?"
        params.append(int(medicine_id))
    search = (search or "").strip()
    if search:
        sql += " AND (m.name LIKE ? OR b.batch_number LIKE ?)"
        params += ["%" + search + "%", "%" + search + "%"]
    sql += " ORDER BY m.name, b.expiry_date, b.batch_id"

    rows = query_all(sql, tuple(params))
    for row in rows:
        row["expiry_status"] = expiry_status(row["days_to_expiry"])
    return rows


def add_batch(medicine_id, data):
    """Receive a new batch of stock for an existing medicine."""
    clean = _validate_batch(data, adding=True)
    with db_session() as conn:
        _require_medicine(conn, medicine_id)
        return _insert_batch(conn, medicine_id, clean)


def update_batch(batch_id, data):
    """
    Edit a batch. If the quantity changes, the difference is recorded as an
    ADJUSTMENT in stock_movements so the audit trail stays accurate.
    """
    clean = _validate_batch(data, adding=False)
    with db_session() as conn:
        old = conn.execute(
            "SELECT * FROM medicine_batches WHERE batch_id = ?", (batch_id,)
        ).fetchone()
        if not old:
            raise ValueError("Batch not found.")

        if conn.execute(
            """SELECT 1 FROM medicine_batches
               WHERE medicine_id = ? AND batch_number = ? AND batch_id != ?""",
            (old["medicine_id"], clean["batch_number"], batch_id),
        ).fetchone():
            raise ValueError("Batch %s already exists for this medicine." % clean["batch_number"])

        conn.execute(
            """UPDATE medicine_batches
               SET batch_number = ?, manufacture_date = ?, expiry_date = ?,
                   quantity = ?, purchase_price = ?, received_date = ?
               WHERE batch_id = ?""",
            (clean["batch_number"], clean["manufacture_date"], clean["expiry_date"],
             clean["quantity"], clean["purchase_price"], clean["received_date"], batch_id),
        )

        difference = clean["quantity"] - old["quantity"]
        if difference != 0:
            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note)
                   VALUES (?, ?, 'ADJUSTMENT', ?, ?, 'Manual stock correction')""",
                (old["medicine_id"], batch_id, difference, clean["batch_number"]),
            )
    return True


def delete_batch(batch_id):
    """
    Delete a batch that was added by mistake.
    A batch that appears on any bill cannot be deleted (it would break billing
    history); set its quantity to 0 instead.
    """
    with db_session() as conn:
        if not conn.execute(
            "SELECT 1 FROM medicine_batches WHERE batch_id = ?", (batch_id,)
        ).fetchone():
            raise ValueError("Batch not found.")

        if conn.execute(
            "SELECT 1 FROM bill_items WHERE batch_id = ? LIMIT 1", (batch_id,)
        ).fetchone():
            raise ValueError(
                "This batch has billing history and cannot be deleted. "
                "Set its quantity to 0 instead."
            )

        conn.execute("DELETE FROM stock_movements WHERE batch_id = ?", (batch_id,))
        conn.execute("DELETE FROM medicine_batches WHERE batch_id = ?", (batch_id,))
    return True


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------
def _validate_supplier(data):
    phone = _text(data.get("phone"), "Phone", False, 20)
    if phone and len(re.sub(r"\D", "", phone)) < 7:
        raise ValueError("Phone number must contain at least 7 digits.")

    email = _text(data.get("email"), "Email", False, 100)
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Email address is not valid.")

    lead = data.get("lead_time_days")
    if _is_empty(lead):
        lead = config.DEFAULT_LEAD_TIME_DAYS
    else:
        lead = _number(lead, "Lead time (days)", 0, whole=True)

    return {
        "name": _text(data.get("name"), "Supplier name", True, 100),
        "contact_person": _text(data.get("contact_person"), "Contact person", False, 100),
        "phone": phone,
        "email": email,
        "address": _text(data.get("address"), "Address", False, 200),
        "lead_time_days": lead,
    }


def list_suppliers():
    return query_all(
        """SELECT s.supplier_id, s.name, s.contact_person, s.phone, s.email,
                  s.address, s.lead_time_days,
                  COUNT(m.medicine_id) AS medicine_count
           FROM suppliers s
           LEFT JOIN medicines m ON m.supplier_id = s.supplier_id AND m.is_active = 1
           GROUP BY s.supplier_id
           ORDER BY s.name"""
    )


def add_supplier(data):
    clean = _validate_supplier(data)
    with db_session() as conn:
        if conn.execute(
            "SELECT 1 FROM suppliers WHERE LOWER(name) = LOWER(?)", (clean["name"],)
        ).fetchone():
            raise ValueError("A supplier named %s already exists." % clean["name"])
        cur = conn.execute(
            """INSERT INTO suppliers
               (name, contact_person, phone, email, address, lead_time_days)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (clean["name"], clean["contact_person"], clean["phone"], clean["email"],
             clean["address"], clean["lead_time_days"]),
        )
        return cur.lastrowid


def update_supplier(supplier_id, data):
    clean = _validate_supplier(data)
    with db_session() as conn:
        if not conn.execute(
            "SELECT 1 FROM suppliers WHERE supplier_id = ?", (supplier_id,)
        ).fetchone():
            raise ValueError("Supplier not found.")
        if conn.execute(
            "SELECT 1 FROM suppliers WHERE LOWER(name) = LOWER(?) AND supplier_id != ?",
            (clean["name"], supplier_id),
        ).fetchone():
            raise ValueError("A supplier named %s already exists." % clean["name"])
        conn.execute(
            """UPDATE suppliers
               SET name = ?, contact_person = ?, phone = ?, email = ?,
                   address = ?, lead_time_days = ?
               WHERE supplier_id = ?""",
            (clean["name"], clean["contact_person"], clean["phone"], clean["email"],
             clean["address"], clean["lead_time_days"], supplier_id),
        )
    return True