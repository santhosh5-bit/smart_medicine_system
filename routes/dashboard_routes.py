"""
routes/dashboard_routes.py
API endpoints for the Dashboard page and the Analytics page.

  GET /api/dashboard                 everything the dashboard shows in one call:
                                     cards, risk summary, threshold vs forecast,
                                     top risk medicines, fast/slow movers,
                                     recent bills, alerts and chart data
  GET /api/dashboard/sales-trend     daily revenue, bills and units (days, default 30)
  GET /api/analytics                 charts and statistics for the Analytics page
                                     (days, default 30)

days must be a whole number from 1 to 365.
"""

from flask import Blueprint, request

from routes import api, ok
from services import dashboard_service as dashboard

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api")


@dashboard_bp.get("/dashboard")
@api
def get_dashboard():
    return ok(dashboard.get_dashboard())


@dashboard_bp.get("/dashboard/sales-trend")
@api
def sales_trend():
    return ok(dashboard.sales_trend(request.args.get("days")))


@dashboard_bp.get("/analytics")
@api
def analytics():
    return ok(dashboard.analytics(request.args.get("days")))