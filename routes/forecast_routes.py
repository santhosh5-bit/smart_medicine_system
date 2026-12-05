"""
routes/forecast_routes.py
API endpoints for Module 3: Demand Forecasting and Shortage Risk Prediction.

  GET /api/forecast               forecast, stock-out date and risk score for every
                                  medicine, highest risk first, plus a risk summary
                                  (method, history_days, risk_level, search)
  GET /api/forecast/<id>          one medicine with chart data: history, moving
                                  average, regression line and 30-day forecast
                                  (method, history_days)
  GET /api/forecast/comparison    threshold method vs forecasting method
                                  (method, history_days)
  GET /api/forecast/movers        fast-moving and slow-moving medicines
                                  (days, top)

method is one of: moving_average, linear_regression, combined (default).
"""

from flask import Blueprint, request

from routes import api, ok
from services import forecasting_service as forecasting

forecast_bp = Blueprint("forecast", __name__, url_prefix="/api")


@forecast_bp.get("/forecast")
@api
def forecast_all():
    rows = forecasting.analyze_all(
        method=request.args.get("method", "combined"),
        history_days=request.args.get("history_days"),
        risk_level_filter=request.args.get("risk_level", ""),
        search=request.args.get("search", ""),
    )
    # The summary describes the rows that are returned (after any filter)
    return ok({"summary": forecasting.risk_summary(rows), "items": rows})


@forecast_bp.get("/forecast/comparison")
@api
def comparison():
    return ok(forecasting.threshold_vs_forecast(
        method=request.args.get("method", "combined"),
        history_days=request.args.get("history_days"),
    ))


@forecast_bp.get("/forecast/movers")
@api
def movers():
    return ok(forecasting.movement_ranking(
        days=request.args.get("days"),
        top=request.args.get("top"),
    ))


@forecast_bp.get("/forecast/<int:medicine_id>")
@api
def forecast_one(medicine_id):
    return ok(forecasting.analyze_medicine(
        medicine_id,
        method=request.args.get("method", "combined"),
        history_days=request.args.get("history_days"),
    ))