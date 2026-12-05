"""
database.py
Creates the SQLite database, defines all tables, and provides helpers for
opening connections and running safe transactions.
"""

import os
import sqlite3
from contextlib import contextmanager

import config


def get_connection():
    """Open a new SQLite connection with foreign keys enabled and dict-like rows."""
    os.makedirs(config.INSTANCE_DIR, exist_ok=True)
    conn = sqlite3.connect(config.DATABASE_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def db_session():
    """
    Transaction helper.
    Usage:
        with db_session() as conn:
            conn.execute(...)
    Everything inside the 'with' block is saved together (commit).
    If any error happens, everything is undone (rollback), so the
    database is never left half-updated. This is what prevents
    duplicate or partial stock deductions during billing.
    """
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query_all(sql, params=()):
    """Run a SELECT and return a list of dictionaries."""
    conn = get_connection()
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def query_one(sql, params=()):
    """Run a SELECT and return one dictionary (or None)."""
    conn = get_connection()
    try:
        row = conn.execute(sql, params).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS suppliers (
    supplier_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    contact_person  TEXT,
    phone           TEXT,
    email           TEXT,
    address         TEXT,
    lead_time_days  INTEGER NOT NULL DEFAULT 5 CHECK (lead_time_days >= 0)
);

CREATE TABLE IF NOT EXISTS medicines (
    medicine_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_code   TEXT NOT NULL UNIQUE,
    name            TEXT NOT NULL,
    category        TEXT NOT NULL,
    dosage          TEXT,
    unit            TEXT NOT NULL DEFAULT 'Tablet',
    unit_price      REAL NOT NULL CHECK (unit_price >= 0),
    reorder_level   INTEGER NOT NULL DEFAULT 20 CHECK (reorder_level >= 0),
    supplier_id     INTEGER,
    is_active       INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (supplier_id) REFERENCES suppliers (supplier_id)
);

CREATE TABLE IF NOT EXISTS medicine_batches (
    batch_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id     INTEGER NOT NULL,
    batch_number    TEXT NOT NULL,
    manufacture_date TEXT,
    expiry_date     TEXT NOT NULL,
    quantity        INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
    purchase_price  REAL NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
    received_date   TEXT NOT NULL DEFAULT (date('now', 'localtime')),
    FOREIGN KEY (medicine_id) REFERENCES medicines (medicine_id) ON DELETE CASCADE,
    UNIQUE (medicine_id, batch_number)
);

CREATE TABLE IF NOT EXISTS bills (
    bill_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_number     TEXT NOT NULL UNIQUE,
    customer_name   TEXT,
    customer_phone  TEXT,
    subtotal        REAL NOT NULL DEFAULT 0,
    discount        REAL NOT NULL DEFAULT 0,
    tax             REAL NOT NULL DEFAULT 0,
    total           REAL NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'CONFIRMED'
                    CHECK (status IN ('CONFIRMED', 'CANCELLED')),
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    cancelled_at    TEXT
);

CREATE TABLE IF NOT EXISTS bill_items (
    item_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id         INTEGER NOT NULL,
    medicine_id     INTEGER NOT NULL,
    batch_id        INTEGER NOT NULL,
    quantity        INTEGER NOT NULL CHECK (quantity > 0),
    unit_price      REAL NOT NULL,
    line_total      REAL NOT NULL,
    FOREIGN KEY (bill_id) REFERENCES bills (bill_id) ON DELETE CASCADE,
    FOREIGN KEY (medicine_id) REFERENCES medicines (medicine_id),
    FOREIGN KEY (batch_id) REFERENCES medicine_batches (batch_id)
);

CREATE TABLE IF NOT EXISTS sales_history (
    sale_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    bill_id         INTEGER NOT NULL,
    medicine_id     INTEGER NOT NULL,
    sale_date       TEXT NOT NULL,
    sale_timestamp  TEXT NOT NULL,
    quantity        INTEGER NOT NULL CHECK (quantity > 0),
    revenue         REAL NOT NULL,
    FOREIGN KEY (bill_id) REFERENCES bills (bill_id) ON DELETE CASCADE,
    FOREIGN KEY (medicine_id) REFERENCES medicines (medicine_id)
);

CREATE TABLE IF NOT EXISTS stock_movements (
    movement_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    medicine_id     INTEGER NOT NULL,
    batch_id        INTEGER,
    movement_type   TEXT NOT NULL
                    CHECK (movement_type IN
                        ('PURCHASE', 'SALE', 'CANCEL_RESTORE', 'ADJUSTMENT', 'EXPIRED')),
    quantity        INTEGER NOT NULL,
    reference       TEXT,
    note            TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (medicine_id) REFERENCES medicines (medicine_id),
    FOREIGN KEY (batch_id) REFERENCES medicine_batches (batch_id)
);

CREATE INDEX IF NOT EXISTS idx_batches_medicine ON medicine_batches (medicine_id);
CREATE INDEX IF NOT EXISTS idx_batches_expiry   ON medicine_batches (expiry_date);
CREATE INDEX IF NOT EXISTS idx_sales_date       ON sales_history (sale_date);
CREATE INDEX IF NOT EXISTS idx_sales_medicine   ON sales_history (medicine_id);
CREATE INDEX IF NOT EXISTS idx_bill_items_bill  ON bill_items (bill_id);
CREATE INDEX IF NOT EXISTS idx_movements_med    ON stock_movements (medicine_id);
"""


def init_db():
    """Create all tables if they do not already exist."""
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def reset_db():
    """Delete the database file and recreate empty tables (used by seed_data.py)."""
    if os.path.exists(config.DATABASE_PATH):
        os.remove(config.DATABASE_PATH)
    init_db()


if __name__ == "__main__":
    init_db()
    print("Database created at:", config.DATABASE_PATH)