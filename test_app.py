"""
test_app.py
Tests app.py with Flask's test client (no server needed).
This test only reads data; it changes nothing.
"""

from app import app

client = app.test_client()


def check(label, condition):
    print(("PASS  " if condition else "FAIL  ") + label)


print("--- Application ---")
r = client.get("/api/health")
check("health check works (%s)" % r.get_json()["data"],
      r.status_code == 200 and r.get_json()["data"]["medicines"] == 34)

api_rules = [rule for rule in app.url_map.iter_rules() if rule.rule.startswith("/api/")]
check("all API routes are registered (%d)" % len(api_rules), len(api_rules) >= 38)

print()
print("--- Pages ---")
pages = ["/", "/inventory", "/billing", "/forecasting", "/expiry",
         "/reorder", "/analytics", "/settings"]
for url in pages:
    r = client.get(url)
    check("GET %s returns 200 (HTML)" % url,
          r.status_code == 200 and "text/html" in r.content_type)

print()
print("--- Static files ---")
check("style.css is served", client.get("/static/css/style.css").status_code == 200)
check("main.js is served", client.get("/static/js/main.js").status_code == 200)

print()
print("--- API through the full app ---")
for url in ["/api/medicines", "/api/billing/medicines", "/api/bills", "/api/forecast",
            "/api/expiry", "/api/reorder", "/api/dashboard", "/api/analytics"]:
    r = client.get(url)
    check("GET %s returns 200 with success = true" % url,
          r.status_code == 200 and r.get_json()["success"] is True)

print()
print("--- Errors ---")
r = client.get("/api/does-not-exist")
check("unknown API address gives JSON 404 ('%s')" % r.get_json()["error"],
      r.status_code == 404 and r.get_json()["success"] is False)
r = client.delete("/api/forecast")
check("wrong method gives JSON 405", r.status_code == 405 and r.get_json()["success"] is False)
r = client.get("/no-such-page")
check("unknown page gives 404", r.status_code == 404 and "text/html" in r.content_type)
r = client.get("/api/medicines/99999")
check("missing medicine still gives 404 JSON", r.status_code == 404 and r.get_json()["success"] is False)

print("\nTest finished. This test did not change any data.")