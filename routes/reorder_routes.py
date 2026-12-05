"""
routes/reorder_routes.py
API endpoints for Module 4 (second half): Intelligent Reorder Recommendation.

  GET /api/reorder                  recommendation for every medicine, most urgent
                                    first, plus a summary
                                    (review_days, service_z, priority,
                                     only_needed, search)
  GET /api/reorder/orders           medicines to order, grouped by supplier
                                    (review_days, service_z)
  GET /api/reorder/<medicine_id>    one recommendation with the step-by-step
                                    calculation (review_days, service_z)

review_days : days of demand to cover after delivery (default 30)
service_z   : Z-score for safety stock (default 1.65, about 95% service level)
priority    : CRITICAL, HIGH, MEDIUM, LOW or NONE
only_needed : true / 1 / yes returns only medicines that must be ordered
"""

from flask import Blueprint, request

from routes import api, ok
from services import reorder_service as reorder

reorder_bp = Blueprint("reorder", __name__, url_prefix="/api")


def _flag(name):
    """True when the query parameter is true, 1 or yes."""
    return request.args.get(name, "").strip().lower() in ("1", "true", "yes")


@reorder_bp.get("/reorder")
@api
def reorder_all():
    rows = reorder.recommendations(
        review_days=request.args.get("review_days"),
        service_z=request.args.get("service_z"),
        priority=request.args.get("priority", ""),
        only_needed=_flag("only_needed"),
        search=request.args.get("search", ""),
    )
    return ok({"summary": reorder.reorder_summary(rows), "items": rows})


@reorder_bp.get("/reorder/orders")
@api
def reorder_orders():
    return ok(reorder.purchase_orders(
        review_days=request.args.get("review_days"),
        service_z=request.args.get("service_z"),
    ))


@reorder_bp.get("/reorder/<int:medicine_id>")
@api
def reorder_one(medicine_id):
    return ok(reorder.reorder_detail(
        medicine_id,
        review_days=request.args.get("review_days"),
        service_z=request.args.get("service_z"),
    ))