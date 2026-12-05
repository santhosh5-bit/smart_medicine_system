"""
seed_data.py
Fills the database with realistic sample data for testing:
  - 6 suppliers (each with a lead time)
  - 34 medicines with batches (different expiry dates)
  - about 90 days of real billing history (bills, bill_items,
    sales_history and stock_movements)

Stock logic: the first batch of each medicine is created with
(final stock + all units sold), and at the end the sold units are deducted,
so every medicine finishes with exactly its planned stock on the shelf.

WARNING: running this file DELETES the existing database and rebuilds it.
Run:  python seed_data.py
"""

import random
from datetime import datetime, timedelta

import numpy as np

import config
import database

RANDOM_SEED = 42
HISTORY_DAYS = config.HISTORY_DAYS_FOR_FORECAST  # 90

# ---------------------------------------------------------------------------
# Suppliers: (name, contact person, phone, email, address, lead time in days)
# ---------------------------------------------------------------------------
SUPPLIERS = [
    ("Sri Murugan Pharma Distributors", "R. Murugan", "+91 94430 11001",
     "orders@srimurugan.example", "Madurai, Tamil Nadu", 3),
    ("Apollo Wholesale Medicals", "S. Karthik", "+91 98400 22002",
     "sales@apollowholesale.example", "Chennai, Tamil Nadu", 5),
    ("Kovai Health Supplies", "M. Priya", "+91 97900 33003",
     "care@kovaihealth.example", "Coimbatore, Tamil Nadu", 6),
    ("Southern Drug House", "A. Venkatesh", "+91 94860 44004",
     "info@southerndrug.example", "Tiruchirappalli, Tamil Nadu", 4),
    ("National Pharma Traders", "K. Suresh", "+91 98450 55005",
     "supply@nationalpharma.example", "Bengaluru, Karnataka", 8),
    ("LifeLine Biotech Distributors", "N. Anitha", "+91 99890 66006",
     "orders@lifelinebiotech.example", "Hyderabad, Telangana", 10),
]

# ---------------------------------------------------------------------------
# Medicines:
# (code, name, category, dosage, unit, unit_price, reorder_level,
#  supplier_index, base_daily_demand, trend, cover_days, expiry_profile)
#
# base_daily_demand : average units sold per day at the start of history
# trend             : change in demand over 90 days (0.30 = +30%, -0.10 = -10%)
# cover_days        : how many days of stock are on the shelf TODAY
# expiry_profile    : when the first batch expires (see EXPIRY_OFFSETS)
#
# Several rows are designed so that the simple threshold method and the
# forecasting method DISAGREE (great for the comparison feature):
#   - Paracetamol, Omeprazole, Amoxicillin: stock is above the threshold
#     but will run out within days (threshold misses the shortage).
#   - Prednisolone: stock is below the threshold but lasts about a month
#     (threshold gives a false alarm).
# ---------------------------------------------------------------------------
MEDICINES = [
    ("MED001", "Paracetamol", "Analgesic", "500 mg", "Strip", 15.0, 20, 0, 14.0, 0.15, 6, "normal"),
    ("MED002", "Dolo 650", "Analgesic", "650 mg", "Strip", 30.0, 25, 0, 11.0, 0.10, 14, "normal"),
    ("MED003", "Ibuprofen", "Analgesic", "400 mg", "Strip", 22.0, 20, 1, 5.0, 0.0, 40, "normal"),
    ("MED004", "Diclofenac Gel", "Topical", "30 g", "Tube", 85.0, 10, 1, 2.5, 0.0, 30, "soon90"),
    ("MED005", "Amoxicillin", "Antibiotic", "500 mg", "Strip", 85.0, 20, 2, 6.0, 0.20, 9, "normal"),
    ("MED006", "Azithromycin", "Antibiotic", "500 mg", "Strip", 120.0, 15, 2, 3.5, 0.10, 35, "normal"),
    ("MED007", "Ciprofloxacin", "Antibiotic", "500 mg", "Strip", 70.0, 15, 2, 2.5, -0.10, 90, "soon60"),
    ("MED008", "Cefixime", "Antibiotic", "200 mg", "Strip", 110.0, 15, 3, 2.0, 0.0, 28, "normal"),
    ("MED009", "Pantoprazole", "Gastro", "40 mg", "Strip", 95.0, 20, 3, 9.0, 0.05, 22, "normal"),
    ("MED010", "Omeprazole", "Gastro", "20 mg", "Strip", 55.0, 20, 3, 6.0, 0.0, 5, "normal"),
    ("MED011", "Antacid Gel", "Antacid", "200 ml", "Bottle", 120.0, 10, 0, 2.0, 0.10, 38, "normal"),
    ("MED012", "Cetirizine", "Antihistamine", "10 mg", "Strip", 25.0, 20, 0, 8.0, 0.30, 12, "normal"),
    ("MED013", "Levocetirizine", "Antihistamine", "5 mg", "Strip", 45.0, 15, 4, 3.0, 0.10, 50, "normal"),
    ("MED014", "Montelukast", "Respiratory", "10 mg", "Strip", 150.0, 15, 4, 3.0, 0.20, 30, "normal"),
    ("MED015", "Salbutamol Inhaler", "Respiratory", "100 mcg", "Inhaler", 160.0, 8, 4, 1.2, 0.0, 3, "normal"),
    ("MED016", "Metformin", "Antidiabetic", "500 mg", "Strip", 30.0, 30, 1, 10.0, 0.05, 25, "normal"),
    ("MED017", "Glimepiride", "Antidiabetic", "2 mg", "Strip", 65.0, 15, 1, 4.0, 0.0, 30, "normal"),
    ("MED018", "Insulin Glargine", "Antidiabetic", "100 IU/ml", "Vial", 650.0, 5, 5, 0.8, 0.0, 20, "soon30"),
    ("MED019", "Amlodipine", "Antihypertensive", "5 mg", "Strip", 28.0, 25, 0, 9.0, 0.0, 18, "normal"),
    ("MED020", "Telmisartan", "Antihypertensive", "40 mg", "Strip", 75.0, 20, 0, 6.0, 0.05, 32, "normal"),
    ("MED021", "Atorvastatin", "Cardiac", "10 mg", "Strip", 90.0, 20, 3, 7.0, 0.10, 7, "normal"),
    ("MED022", "Aspirin", "Cardiac", "75 mg", "Strip", 18.0, 20, 3, 4.0, 0.0, 60, "normal"),
    ("MED023", "Vitamin D3", "Vitamin", "60000 IU", "Sachet", 40.0, 15, 4, 4.0, 0.10, 90, "soon60"),
    ("MED024", "Vitamin C", "Vitamin", "500 mg", "Strip", 30.0, 20, 4, 5.0, 0.25, 33, "normal"),
    ("MED025", "B-Complex", "Vitamin", "Capsule", "Strip", 40.0, 20, 1, 4.5, 0.0, 40, "normal"),
    ("MED026", "Calcium + D3", "Vitamin", "500 mg", "Strip", 85.0, 15, 4, 3.0, 0.0, 35, "normal"),
    ("MED027", "Cough Syrup", "Cough & Cold", "100 ml", "Bottle", 110.0, 12, 2, 3.5, 0.35, 10, "normal"),
    ("MED028", "Ambroxol Syrup", "Cough & Cold", "100 ml", "Bottle", 85.0, 12, 2, 2.0, 0.20, 40, "soon30"),
    ("MED029", "ORS Powder", "Rehydration", "21.8 g", "Sachet", 22.0, 30, 0, 7.0, 0.10, 15, "normal"),
    ("MED030", "Povidone Iodine", "Topical", "5% 100 ml", "Bottle", 70.0, 10, 1, 1.5, 0.0, 55, "normal"),
    ("MED031", "Clotrimazole Cream", "Topical", "15 g", "Tube", 65.0, 10, 3, 1.3, 0.0, 60, "soon90"),
    ("MED032", "Domperidone", "Gastro", "10 mg", "Strip", 32.0, 20, 3, 4.0, 0.0, 2.5, "normal"),
    ("MED033", "Warfarin", "Cardiac", "5 mg", "Strip", 45.0, 10, 5, 0.4, 0.0, 90, "normal"),
    ("MED034", "Prednisolone", "Steroid", "10 mg", "Strip", 60.0, 20, 5, 0.5, 0.0, 30, "soon60"),
]

# Days from today until each batch expires (first batch = earliest expiry)
EXPIRY_OFFSETS = {
    "normal": [200, 365, 540],
    "soon30": [14, 180, 420],
    "soon60": [45, 200, 450],
    "soon90": [75, 220, 480],
}

# Demand is lower on Sundays and higher on Mondays (Monday = 0)
WEEKDAY_FACTOR = {0: 1.15, 1: 1.05, 2: 1.0, 3: 1.0, 4: 1.05, 5: 0.95, 6: 0.7}

# An already-expired batch left on the shelf (to demonstrate expiry alerts):
# medicine_code -> (quantity, days since it expired)
EXPIRED_EXTRA = {"MED012": (14, 12)}

CUSTOMER_NAMES = [
    "Arun Kumar", "Meena Lakshmi", "Karthik Raja", "Divya Bharathi",
    "Senthil Nathan", "Priya Dharshini", "Rajesh Kannan", "Lakshmi Devi",
    "Mohammed Ismail", "Anitha Selvam", "Vignesh Babu", "Revathi Sundar",
    "Ganesh Prabhu", "Kavitha Murali", "Suresh Pandian",
]


def fmt_date(d):
    return d.strftime("%Y-%m-%d")


def fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def simulate_sales(now):
    """
    Create daily demand for every medicine using a Poisson random process.
    Demand depends on the base level, trend, weekday and random noise.
    Returns (plan, totals):
        plan   = list of (date, [(medicine_index, quantity), ...])
        totals = total units sold per medicine over the whole history
    """
    rng = np.random.default_rng(RANDOM_SEED)
    today = now.date()
    start = today - timedelta(days=HISTORY_DAYS)

    minutes_now = now.hour * 60 + now.minute
    elapsed = (min(minutes_now, 21 * 60) - 8 * 60) / (13 * 60)
    elapsed = max(0.0, min(1.0, elapsed))

    plan = []
    totals = [0] * len(MEDICINES)

    for offset in range(HISTORY_DAYS + 1):          # last day = today
        day = start + timedelta(days=offset)
        fraction = elapsed if day == today else 1.0
        if day == today and fraction < 0.1:
            continue                                  # too early for today's sales

        progress = offset / HISTORY_DAYS
        items = []
        for idx, med in enumerate(MEDICINES):
            base, trend = med[8], med[9]
            mean = base * (1 + trend * progress) * WEEKDAY_FACTOR[day.weekday()] * fraction
            mean *= rng.uniform(0.85, 1.15)
            qty = int(rng.poisson(max(mean, 0.0)))
            if qty > 0:
                items.append((idx, qty))
                totals[idx] += qty
        plan.append((day, items))

    return plan, totals


def split_stock(total, profile):
    """Split the final stock of a medicine into 1 to 3 batch quantities."""
    if total >= 9:
        n = 3
    elif total >= 3:
        n = 2
    else:
        n = 1

    if n == 1:
        return [total]

    first_share = 0.5 if profile == "normal" else 0.7
    if n == 3 and profile == "normal":
        first_share = 0.3
    first = max(1, min(round(total * first_share), total - 1))
    remaining = total - first

    if n == 2:
        return [first, remaining]
    second = remaining // 2
    return [first, second, remaining - second]


def insert_suppliers(conn):
    supplier_ids = []
    for s in SUPPLIERS:
        cur = conn.execute(
            """INSERT INTO suppliers
               (name, contact_person, phone, email, address, lead_time_days)
               VALUES (?, ?, ?, ?, ?, ?)""",
            s,
        )
        supplier_ids.append(cur.lastrowid)
    return supplier_ids


def insert_medicines_and_batches(conn, supplier_ids, totals, today):
    """
    Insert medicines and batches.
    FEFO rule: all historical sales are taken from the batch that expires
    first (batch 1). So batch 1 starts with (final stock + total sold) and,
    after the sales are deducted at the end of main(), holds exactly its
    planned final quantity.
    """
    med_ids = []
    batch0_ids = []

    for idx, med in enumerate(MEDICINES):
        (code, name, category, dosage, unit, price, reorder,
         sup_idx, base, trend, cover, profile) = med

        cur = conn.execute(
            """INSERT INTO medicines
               (medicine_code, name, category, dosage, unit, unit_price,
                reorder_level, supplier_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (code, name, category, dosage, unit, price, reorder, supplier_ids[sup_idx]),
        )
        med_id = cur.lastrowid
        med_ids.append(med_id)

        final_stock = max(1, int(round(base * cover)))
        parts = split_stock(final_stock, profile)
        offsets = EXPIRY_OFFSETS[profile]

        for k, final_qty in enumerate(parts):
            expiry = today + timedelta(days=offsets[k])
            manufacture = expiry - timedelta(days=730)
            if k == 0:
                initial_qty = final_qty + totals[idx]
                received = today - timedelta(days=HISTORY_DAYS + 10)
            else:
                initial_qty = final_qty
                received = today - timedelta(days=25 if k == 1 else 7)

            batch_number = "%s-%02d" % (code.replace("MED", "B"), k + 1)
            cur = conn.execute(
                """INSERT INTO medicine_batches
                   (medicine_id, batch_number, manufacture_date, expiry_date,
                    quantity, purchase_price, received_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (med_id, batch_number, fmt_date(manufacture), fmt_date(expiry),
                 initial_qty, round(price * 0.7, 2), fmt_date(received)),
            )
            batch_id = cur.lastrowid
            if k == 0:
                batch0_ids.append(batch_id)

            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                   VALUES (?, ?, 'PURCHASE', ?, ?, ?, ?)""",
                (med_id, batch_id, initial_qty, batch_number,
                 "Stock received from supplier", fmt_date(received) + " 09:00:00"),
            )

        # Optional already-expired batch (demonstrates expiry alerts)
        if code in EXPIRED_EXTRA:
            qty, days_ago = EXPIRED_EXTRA[code]
            expiry = today - timedelta(days=days_ago)
            received = today - timedelta(days=300)
            batch_number = "%s-OLD" % code.replace("MED", "B")
            cur = conn.execute(
                """INSERT INTO medicine_batches
                   (medicine_id, batch_number, manufacture_date, expiry_date,
                    quantity, purchase_price, received_date)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (med_id, batch_number, fmt_date(expiry - timedelta(days=730)),
                 fmt_date(expiry), qty, round(price * 0.7, 2), fmt_date(received)),
            )
            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                   VALUES (?, ?, 'PURCHASE', ?, ?, ?, ?)""",
                (med_id, cur.lastrowid, qty, batch_number,
                 "Stock received from supplier", fmt_date(received) + " 09:00:00"),
            )

    return med_ids, batch0_ids


def random_customer():
    """60% of bills have a named customer, the rest are walk-in customers."""
    if random.random() < 0.6:
        phone = "%d%09d" % (random.choice([9, 8, 7, 6]), random.randint(0, 999999999))
        return random.choice(CUSTOMER_NAMES), phone
    return "Walk-in Customer", None


def insert_bills(conn, plan, med_ids, batch0_ids, now):
    """Turn the simulated daily demand into real bills, items and sales history."""
    today = now.date()
    minutes_now = now.hour * 60 + now.minute
    stats = {"bills": 0, "items": 0, "revenue": 0.0}

    for day, items in plan:
        if not items:
            continue

        items = list(items)
        random.shuffle(items)

        # Group the day's sales into bills of 1 to 4 medicines each
        groups = []
        pos = 0
        while pos < len(items):
            size = random.randint(1, 4)
            groups.append(items[pos:pos + size])
            pos += size

        end_minute = minutes_now if day == today else 21 * 60
        end_minute = max(end_minute, 8 * 60 + 1)
        minutes = sorted(random.randint(8 * 60, end_minute) for _ in groups)

        for seq, (group, minute) in enumerate(zip(groups, minutes), start=1):
            created = datetime.combine(day, datetime.min.time()) + timedelta(
                minutes=minute, seconds=random.randint(0, 59))
            created_text = fmt_dt(created)
            bill_number = "BILL-%s-%04d" % (day.strftime("%Y%m%d"), seq)

            lines = []
            for idx, qty in group:
                price = MEDICINES[idx][5]
                lines.append((idx, qty, price, round(qty * price, 2)))

            subtotal = round(sum(line[3] for line in lines), 2)
            tax = round(subtotal * config.GST_PERCENT / 100, 2)
            total = round(subtotal + tax, 2)
            name, phone = random_customer()

            cur = conn.execute(
                """INSERT INTO bills
                   (bill_number, customer_name, customer_phone, subtotal,
                    discount, tax, total, status, created_at)
                   VALUES (?, ?, ?, ?, 0, ?, ?, 'CONFIRMED', ?)""",
                (bill_number, name, phone, subtotal, tax, total, created_text),
            )
            bill_id = cur.lastrowid

            for idx, qty, price, line_total in lines:
                med_id = med_ids[idx]
                batch_id = batch0_ids[idx]
                conn.execute(
                    """INSERT INTO bill_items
                       (bill_id, medicine_id, batch_id, quantity, unit_price, line_total)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (bill_id, med_id, batch_id, qty, price, line_total),
                )
                conn.execute(
                    """INSERT INTO sales_history
                       (bill_id, medicine_id, sale_date, sale_timestamp, quantity, revenue)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (bill_id, med_id, fmt_date(day), created_text, qty, line_total),
                )
                conn.execute(
                    """INSERT INTO stock_movements
                       (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                       VALUES (?, ?, 'SALE', ?, ?, 'Billing sale', ?)""",
                    (med_id, batch_id, -qty, bill_number, created_text),
                )
                stats["items"] += 1

            stats["bills"] += 1
            stats["revenue"] += total

    return stats


def insert_cancelled_bills(conn, med_ids, batch0_ids, today):
    """
    Two cancelled bills for demonstration. A cancelled bill has its stock
    restored (net stock change = 0) and NO sales_history rows, so cancelled
    sales never affect forecasting.
    """
    demos = [
        # (days ago, hour, [(medicine_index, quantity), ...], bill sequence)
        (5, 15, [(0, 2), (4, 1)], 9001),
        (2, 11, [(8, 3), (15, 1)], 9002),
    ]
    for days_ago, hour, lines_in, seq in demos:
        day = today - timedelta(days=days_ago)
        created = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, minutes=12)
        cancelled = created + timedelta(minutes=25)
        bill_number = "BILL-%s-%04d" % (day.strftime("%Y%m%d"), seq)

        lines = []
        for idx, qty in lines_in:
            price = MEDICINES[idx][5]
            lines.append((idx, qty, price, round(qty * price, 2)))
        subtotal = round(sum(line[3] for line in lines), 2)

        cur = conn.execute(
            """INSERT INTO bills
               (bill_number, customer_name, customer_phone, subtotal, discount,
                tax, total, status, created_at, cancelled_at)
               VALUES (?, 'Walk-in Customer', NULL, ?, 0, 0, ?, 'CANCELLED', ?, ?)""",
            (bill_number, subtotal, subtotal, fmt_dt(created), fmt_dt(cancelled)),
        )
        bill_id = cur.lastrowid

        for idx, qty, price, line_total in lines:
            med_id = med_ids[idx]
            batch_id = batch0_ids[idx]
            conn.execute(
                """INSERT INTO bill_items
                   (bill_id, medicine_id, batch_id, quantity, unit_price, line_total)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (bill_id, med_id, batch_id, qty, price, line_total),
            )
            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                   VALUES (?, ?, 'SALE', ?, ?, 'Billing sale', ?)""",
                (med_id, batch_id, -qty, bill_number, fmt_dt(created)),
            )
            conn.execute(
                """INSERT INTO stock_movements
                   (medicine_id, batch_id, movement_type, quantity, reference, note, created_at)
                   VALUES (?, ?, 'CANCEL_RESTORE', ?, ?, 'Bill cancelled - stock restored', ?)""",
                (med_id, batch_id, qty, bill_number, fmt_dt(cancelled)),
            )


def deduct_sold_stock(conn):
    """
    Take the units sold on CONFIRMED bills out of the batches they came from.
    Cancelled bills are skipped because their stock was restored.
    After this, every batch holds exactly its planned final quantity.
    """
    conn.execute(
        """UPDATE medicine_batches
           SET quantity = quantity - COALESCE((
               SELECT SUM(bi.quantity)
               FROM bill_items bi
               JOIN bills b ON b.bill_id = bi.bill_id
               WHERE bi.batch_id = medicine_batches.batch_id
                 AND b.status = 'CONFIRMED'), 0)"""
    )


def print_summary(stats):
    def count(table):
        return database.query_one("SELECT COUNT(*) AS c FROM %s" % table)["c"]

    first_last = database.query_one(
        "SELECT MIN(sale_date) AS first_day, MAX(sale_date) AS last_day FROM sales_history"
    )
    stock = database.query_one("SELECT SUM(quantity) AS q FROM medicine_batches")
    low = database.query_one(
        """SELECT COUNT(*) AS c FROM (
               SELECT m.medicine_id
               FROM medicines m
               LEFT JOIN medicine_batches b
                      ON b.medicine_id = m.medicine_id
                     AND b.expiry_date >= date('now', 'localtime')
               GROUP BY m.medicine_id
               HAVING COALESCE(SUM(b.quantity), 0) <= m.reorder_level
           )"""
    )
    soon = database.query_one(
        """SELECT COUNT(DISTINCT medicine_id) AS c FROM medicine_batches
           WHERE quantity > 0
             AND expiry_date >= date('now', 'localtime')
             AND expiry_date <= date('now', 'localtime', '+90 day')"""
    )
    expired = database.query_one(
        """SELECT COUNT(*) AS c FROM medicine_batches
           WHERE quantity > 0 AND expiry_date < date('now', 'localtime')"""
    )

    print()
    print("Seed data loaded successfully.")
    print("-" * 46)
    print("Suppliers .................. %d" % count("suppliers"))
    print("Medicines .................. %d" % count("medicines"))
    print("Batches .................... %d" % count("medicine_batches"))
    print("Bills ...................... %d" % count("bills"))
    print("Bill items ................. %d" % count("bill_items"))
    print("Sales history rows ......... %d" % count("sales_history"))
    print("Stock movements ............ %d" % count("stock_movements"))
    print("-" * 46)
    print("Sales period ............... %s to %s" % (first_last["first_day"], first_last["last_day"]))
    print("Total sales value .......... Rs. %.2f" % stats["revenue"])
    print("Total units in stock ....... %d" % stock["q"])
    print("Low stock (threshold) ...... %d medicines" % low["c"])
    print("Batches expiring in 90 days  %d medicines" % soon["c"])
    print("Expired batches in stock ... %d" % expired["c"])


def main():
    random.seed(RANDOM_SEED)
    now = datetime.now()

    print("Resetting database...")
    database.reset_db()

    print("Simulating %d days of billing history..." % HISTORY_DAYS)
    plan, totals = simulate_sales(now)

    with database.db_session() as conn:
        supplier_ids = insert_suppliers(conn)
        med_ids, batch0_ids = insert_medicines_and_batches(conn, supplier_ids, totals, now.date())
        stats = insert_bills(conn, plan, med_ids, batch0_ids, now)
        insert_cancelled_bills(conn, med_ids, batch0_ids, now.date())
        deduct_sold_stock(conn)

    print_summary(stats)


if __name__ == "__main__":
    main()