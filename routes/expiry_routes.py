"""
routes/expiry_routes.py
API endpoints for Module 4 (first half): Expiry Monitoring.

  GET  /api/expiry                      batches with stock and expiry risk, plus a summary
                                        (window, level, search)
  GET  /api/expiry/summary              counts and values for expired, 30, 60 and 90 days
  GET  /api/expiry/fefo/<medicine_id>   the order in which a medicine's batches will be sold
  POST /api/expiry/write-off/<batch_id> write off ONE expired batch
  POST /api/expiry/write-off-all        write off every expired batch that still has stock

window : expired, or a number of days (30, 60, 90 ...)
level  : EXPIRED, HIGH, MEDIUM, LOW or SAFE
"""

from flask import Blueprint, request

from routes import api, ok
from services import expiry_service as expiry

expiry_bp = Blueprint("expiry", __name__, url_prefix="/api")


@expiry_bp.get("/expiry")
@api
def expiry_list():
    rows = expiry.expiry_report(
        window=request.args.get("window", ""),
        level=request.args.get("level", ""),
        search=request.args.get("search", ""),
    )
    return ok({"summary": expiry.expiry_summary(), "items": rows})


@expiry_bp.get("/expiry/summary")
@api
def expiry_summary():
    return ok(expiry.expiry_summary())


@expiry_bp.get("/expiry/fefo/<int:medicine_id>")
@api
def fefo(medicine_id):
    return ok(expiry.fefo_queue(medicine_id))


@expiry_bp.post("/expiry/write-off/<int:batch_id>")
@api
def write_off(batch_id):
    return ok(expiry.write_off_expired(batch_id))


@expiry_bp.post("/expiry/write-off-all")
@api
def write_off_all():
    return ok(expiry.write_off_all_expired())