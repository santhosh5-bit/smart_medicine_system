"""
test_inventory.py
Automatic test for services/inventory_service.py.
It creates a temporary test medicine, checks every feature, then cleans up.
Requires the database created by seed_data.py.
"""

import database
from services import inventory_service as inv


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


def raises(func, *args):
    try:
        func(*args)
    except ValueError:
        return True
    return False


# ----- Reading and filtering -----
meds = inv.list_medicines()
check("34 medicines listed (got %d)" % len(meds), len(meds) == 34)

low = inv.list_medicines(status="LOW_STOCK")
check("3 low-stock medicines: " + ", ".join(sorted(m["name"] for m in low)), len(low) == 3)

check("search 'para' finds Paracetamol",
      any(m["name"] == "Paracetamol" for m in inv.list_medicines(search="para")))
check("category filter works",
      all(m["category"] == "Antibiotic" for m in inv.list_medicines(category="Antibiotic")))

cetirizine = [m for m in meds if m["name"] == "Cetirizine"][0]
check("expired Cetirizine batch is not sellable (expired qty = %d)" % cetirizine["expired_stock"],
      cetirizine["expired_stock"] == 14)

summary = inv.inventory_summary()
check("summary: %d units, Rs. %.0f stock value" % (summary["total_quantity"], summary["stock_value"]),
      summary["total_quantity"] > 0)

suppliers = inv.list_suppliers()
check("6 suppliers listed", len(suppliers) == 6)

# ----- Validation -----
base = {"name": "Test Tablet", "category": "Test", "unit": "Strip",
        "unit_price": 10, "reorder_level": 5, "supplier_id": suppliers[0]["supplier_id"]}

check("rejects missing name", raises(inv.add_medicine, dict(base, name="")))
check("rejects negative price", raises(inv.add_medicine, dict(base, unit_price=-5)))
check("rejects expired new batch", raises(
    inv.add_medicine, dict(base, batch_number="X-1", expiry_date="2020-01-01", quantity=5)))
check("rejects bad supplier", raises(inv.add_medicine, dict(base, supplier_id=9999)))

# ----- Add, edit, batches, delete -----
new_id = inv.add_medicine(dict(base, batch_number="T-01", manufacture_date="2026-01-01",
                               expiry_date="2030-01-01", quantity=50, purchase_price=7))
med = inv.get_medicine(new_id)
check("new medicine has 50 sellable units and status IN_STOCK",
      med["sellable_stock"] == 50 and med["status"] == "IN_STOCK")
check("new medicine got an automatic code (%s)" % med["medicine_code"],
      med["medicine_code"] == "MED035")

inv.update_medicine(new_id, dict(base, reorder_level=60))
check("raising reorder level to 60 gives LOW_STOCK",
      inv.get_medicine(new_id)["status"] == "LOW_STOCK")

b2 = inv.add_batch(new_id, {"batch_number": "T-02", "expiry_date": "2031-01-01",
                            "quantity": 10})
check("adding a batch raises stock to 60", inv.get_medicine(new_id)["sellable_stock"] == 60)
check("rejects duplicate batch number", raises(
    inv.add_batch, new_id, {"batch_number": "T-02", "expiry_date": "2031-01-01", "quantity": 1}))

inv.update_batch(b2, {"batch_number": "T-02", "expiry_date": "2031-01-01", "quantity": 25})
check("editing batch quantity to 25 gives stock 75", inv.get_medicine(new_id)["sellable_stock"] == 75)
adj = database.query_one(
    "SELECT COUNT(*) AS c FROM stock_movements WHERE batch_id = ? AND movement_type = 'ADJUSTMENT'", (b2,))
check("ADJUSTMENT movement recorded", adj["c"] == 1)

inv.delete_batch(b2)
check("unsold batch deleted, stock back to 50", inv.get_medicine(new_id)["sellable_stock"] == 50)

billed_batch = inv.list_batches(medicine_id=meds[0]["medicine_id"])[0]["batch_id"]
check("batch with billing history cannot be deleted", raises(inv.delete_batch, billed_batch))

inv.delete_medicine(new_id)
check("deleted medicine disappears from the list",
      inv.get_medicine(new_id) is None and len(inv.list_medicines()) == 34)

# ----- Clean up the test records -----
with database.db_session() as conn:
    conn.execute("DELETE FROM stock_movements WHERE medicine_id = ?", (new_id,))
    conn.execute("DELETE FROM medicine_batches WHERE medicine_id = ?", (new_id,))
    conn.execute("DELETE FROM medicines WHERE medicine_id = ?", (new_id,))

print("\nTest finished. Test records were removed from the database.")