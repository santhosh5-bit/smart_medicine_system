"""
routes/__init__.py
Shared helpers for every API route file.

Every API response has the same shape:
    success:  {"success": true,  "data": ...}
    failure:  {"success": false, "error": "readable message"}

Use @api on a route function. It then:
  * turns a ValueError from a service (validation problem) into a 400 response,
    or a 404 response when the message says "not found";
  * turns any unexpected error into a safe 500 response and logs the details.
"""

from functools import wraps

from flask import current_app, jsonify, request


def ok(data=None, status=200):
    """Success response."""
    return jsonify({"success": True, "data": data}), status


def fail(message, status=400):
    """Error response."""
    return jsonify({"success": False, "error": message}), status


def json_body():
    """The JSON object sent by the browser. Raises ValueError if it is missing or invalid."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise ValueError("Request body must be a JSON object.")
    return body


def api(func):
    """Decorator that converts exceptions into proper JSON error responses."""
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValueError as error:
            message = str(error)
            status = 404 if "not found" in message.lower() else 400
            return fail(message, status)
        except Exception:
            current_app.logger.exception("Unexpected error in %s", func.__name__)
            return fail("Something went wrong on the server. Please try again.", 500)
    return wrapper