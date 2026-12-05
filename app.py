"""
app.py
Starts the Smart Medicine Stock and Shortage Prediction System.

  * registers the 6 API blueprints (inventory, billing, forecast, expiry,
    reorder, dashboard)
  * serves the 8 pages (each one is an HTML template in templates/)
  * returns JSON errors for API problems and a simple page for other errors
  * makes sure the database tables exist when the server starts

Run:   python app.py
Open:  http://127.0.0.1:5000
Stop:  Ctrl+C in the terminal
"""

from flask import Flask, render_template, request

import config
import database
from routes import fail, ok
from routes.billing_routes import billing_bp
from routes.dashboard_routes import dashboard_bp
from routes.expiry_routes import expiry_bp
from routes.forecast_routes import forecast_bp
from routes.inventory_routes import inventory_bp
from routes.reorder_routes import reorder_bp

# (url, key, template file, page title) - the sidebar is built from this list
PAGES = [
    ("/", "dashboard", "dashboard.html", "Dashboard"),
    ("/inventory", "inventory", "inventory.html", "Medicine Inventory"),
    ("/billing", "billing", "billing.html", "Billing"),
    ("/forecasting", "forecasting", "forecasting.html", "Demand Forecasting"),
    ("/expiry", "expiry", "expiry.html", "Expiry Monitoring"),
    ("/reorder", "reorder", "reorder.html", "Smart Reorder"),
    ("/analytics", "analytics", "analytics.html", "Analytics"),
    ("/settings", "settings", "settings.html", "Settings & Theme"),
]

NAV_ITEMS = [{"url": url, "key": key, "label": title} for url, key, _, title in PAGES]


def _page_view(template, key, title):
    """Build the function that shows one page (a function is needed per page)."""
    def view():
        return render_template(template, active=key, page_title=title)
    return view


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.SECRET_KEY
    # Do not cache CSS and JS while developing, so every change shows on refresh
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
    app.config["TEMPLATES_AUTO_RELOAD"] = True

    # Make sure the tables exist (does nothing if they already do)
    database.init_db()

    # ----- API -----
    for blueprint in (inventory_bp, billing_bp, forecast_bp,
                      expiry_bp, reorder_bp, dashboard_bp):
        app.register_blueprint(blueprint)

    @app.get("/api/health")
    def health():
        medicines = database.query_one(
            "SELECT COUNT(*) AS c FROM medicines WHERE is_active = 1")["c"]
        return ok({"status": "running", "medicines": medicines})

    # ----- Pages -----
    for url, key, template, title in PAGES:
        app.add_url_rule(url, endpoint="page_" + key,
                         view_func=_page_view(template, key, title))

    @app.context_processor
    def shared_template_values():
        """Values every template can use (sidebar links, pharmacy details)."""
        return {
            "nav_items": NAV_ITEMS,
            "pharmacy_name": config.PHARMACY_NAME,
            "pharmacy_address": config.PHARMACY_ADDRESS,
            "pharmacy_phone": config.PHARMACY_PHONE,
        }

    # ----- Errors -----
    def wants_json():
        return request.path.startswith("/api/")

    @app.errorhandler(404)
    def not_found(_error):
        if wants_json():
            return fail("API endpoint not found.", 404)
        return ("<h1>404 - Page not found</h1><p><a href='/'>Back to dashboard</a></p>", 404)

    @app.errorhandler(405)
    def wrong_method(_error):
        if wants_json():
            return fail("This method is not allowed for this endpoint.", 405)
        return ("<h1>405 - Method not allowed</h1>", 405)

    @app.errorhandler(500)
    def server_error(_error):
        if wants_json():
            return fail("Something went wrong on the server. Please try again.", 500)
        return ("<h1>500 - Server error</h1><p><a href='/'>Back to dashboard</a></p>", 500)

    return app


app = create_app()

if __name__ == "__main__":
    print("Smart Medicine System running at http://%s:%d" % (config.HOST, config.PORT))
    app.run(host=config.HOST, port=config.PORT, debug=config.DEBUG)