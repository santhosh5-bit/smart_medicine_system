"""
routes/billing_routes.py
API endpoints for Module 2: Billing and Automatic Stock Update.

  GET   /api/billing/medicines          medicines that can be sold now (search)
  GET   /api/billing/preview            FEFO preview: which batches a sale would use
                                        (medicine_id, quantity), changes no stock
  GET   /api/billing/summary            today's and this month's sales
  POST  /api/bills                      confirm a bill and deduct stock
  GET   /api/bills                      bill history (search, status,
                                        date_from, date_to, limit)
  GET   /api/bills/<id>                 one bill with items and pharmacy details
  POST  /api/bills/<id>/cancel          cancel a bill and restore stock
"""

from flask import Blueprint, request

from routes import api, fail, json_body, ok
from services import billing_service as billing

billing_bp = Blueprint("billing", __name__, url_prefix="/api")


# ---------------------------------------------------------------------------
# Billing screen helpers
# ---------------------------------------------------------------------------
@billing_bp.get("/billing/medicines")
@api
def sellable_medicines():
    return ok(billing.search_medicines(request.args.get("search", "")))


@billing_bp.get("/billing/preview")
@api
def preview():
    return ok(billing.preview_fefo(
        request.args.get("medicine_id"),
        request.args.get("quantity"),
    ))


@billing_bp.get("/billing/summary")
@api
def summary():
    return ok(billing.sales_summary())


# ---------------------------------------------------------------------------
# Bills
# ---------------------------------------------------------------------------
@billing_bp.post("/bills")
@api
def create_bill():
    return ok(billing.create_bill(json_body()), 201)


@billing_bp.get("/bills")
@api
def list_bills():
    rows = billing.list_bills(
        search=request.args.get("search", ""),
        status=request.args.get("status", ""),
        date_from=request.args.get("date_from", ""),
        date_to=request.args.get("date_to", ""),
        limit=request.args.get("limit", 100),
    )
    return ok(rows)


@billing_bp.get("/bills/<int:bill_id>")
@api
def get_bill(bill_id):
    bill = billing.get_bill(bill_id)
    if bill is None:
        return fail("Bill not found.", 404)
    return ok(bill)


@billing_bp.post("/bills/<int:bill_id>/cancel")
@api
def cancel_bill(bill_id):
    return ok(billing.cancel_bill(bill_id))