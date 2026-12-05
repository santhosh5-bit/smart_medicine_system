"""
routes/inventory_routes.py
API endpoints for Module 1: medicines, batches and suppliers.

Medicines
  GET    /api/medicines                   list (search, category, status, supplier_id)
  GET    /api/medicines/next-code         next free medicine code
  GET    /api/medicines/<id>              one medicine with its batches
  POST   /api/medicines                   add (optionally with an opening batch)
  PUT    /api/medicines/<id>              edit
  DELETE /api/medicines/<id>              delete (soft delete)
  GET    /api/categories                  category names
  GET    /api/inventory/summary           headline numbers

Batches
  GET    /api/batches                     list (medicine_id, search)
  POST   /api/medicines/<id>/batches      receive a new batch
  PUT    /api/batches/<id>                edit a batch
  DELETE /api/batches/<id>                delete a batch

Suppliers
  GET    /api/suppliers                   list
  POST   /api/suppliers                   add
  PUT    /api/suppliers/<id>              edit
"""

from flask import Blueprint, request

from routes import api, fail, json_body, ok
from services import inventory_service as inventory

inventory_bp = Blueprint("inventory", __name__, url_prefix="/api")


# ---------------------------------------------------------------------------
# Medicines
# ---------------------------------------------------------------------------
@inventory_bp.get("/medicines")
@api
def list_medicines():
    rows = inventory.list_medicines(
        search=request.args.get("search", ""),
        category=request.args.get("category", ""),
        status=request.args.get("status", ""),
        supplier_id=request.args.get("supplier_id"),
    )
    return ok(rows)


@inventory_bp.get("/medicines/next-code")
@api
def next_code():
    return ok({"medicine_code": inventory.next_medicine_code()})


@inventory_bp.get("/medicines/<int:medicine_id>")
@api
def get_medicine(medicine_id):
    medicine = inventory.get_medicine(medicine_id)
    if medicine is None:
        return fail("Medicine not found.", 404)
    return ok(medicine)


@inventory_bp.post("/medicines")
@api
def add_medicine():
    medicine_id = inventory.add_medicine(json_body())
    return ok(inventory.get_medicine(medicine_id), 201)


@inventory_bp.put("/medicines/<int:medicine_id>")
@api
def update_medicine(medicine_id):
    return ok(inventory.update_medicine(medicine_id, json_body()))


@inventory_bp.delete("/medicines/<int:medicine_id>")
@api
def delete_medicine(medicine_id):
    inventory.delete_medicine(medicine_id)
    return ok({"medicine_id": medicine_id, "deleted": True})


@inventory_bp.get("/categories")
@api
def categories():
    return ok(inventory.get_categories())


@inventory_bp.get("/inventory/summary")
@api
def summary():
    return ok(inventory.inventory_summary())


# ---------------------------------------------------------------------------
# Batches
# ---------------------------------------------------------------------------
@inventory_bp.get("/batches")
@api
def list_batches():
    rows = inventory.list_batches(
        medicine_id=request.args.get("medicine_id"),
        search=request.args.get("search", ""),
    )
    return ok(rows)


@inventory_bp.post("/medicines/<int:medicine_id>/batches")
@api
def add_batch(medicine_id):
    batch_id = inventory.add_batch(medicine_id, json_body())
    return ok({"batch_id": batch_id, "medicine_id": medicine_id}, 201)


@inventory_bp.put("/batches/<int:batch_id>")
@api
def update_batch(batch_id):
    inventory.update_batch(batch_id, json_body())
    return ok({"batch_id": batch_id, "updated": True})


@inventory_bp.delete("/batches/<int:batch_id>")
@api
def delete_batch(batch_id):
    inventory.delete_batch(batch_id)
    return ok({"batch_id": batch_id, "deleted": True})


# ---------------------------------------------------------------------------
# Suppliers
# ---------------------------------------------------------------------------
@inventory_bp.get("/suppliers")
@api
def list_suppliers():
    return ok(inventory.list_suppliers())


@inventory_bp.post("/suppliers")
@api
def add_supplier():
    supplier_id = inventory.add_supplier(json_body())
    return ok({"supplier_id": supplier_id}, 201)


@inventory_bp.put("/suppliers/<int:supplier_id>")
@api
def update_supplier(supplier_id):
    inventory.update_supplier(supplier_id, json_body())
    return ok({"supplier_id": supplier_id, "updated": True})