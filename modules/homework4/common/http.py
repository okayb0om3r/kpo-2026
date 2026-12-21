from flask import abort, jsonify, request
from werkzeug.exceptions import HTTPException

MAX_AMOUNT = 10**12


def user_id():
    value = request.headers.get("X-User-Id", "").strip()
    if not value or len(value) > 128:
        abort(400, description="X-User-Id is required (1–128 characters)")
    return value


def body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, description="JSON object required")
    return data


def amount(data):
    value = data.get("amount")
    if type(value) is not int or not 1 <= value <= MAX_AMOUNT:
        abort(400, description="amount must be a positive integer in kopecks, at most 10^12")
    return value


def configure(app):
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

    @app.errorhandler(HTTPException)
    def error(exc):
        return jsonify(error=exc.description), exc.code

    @app.get("/health")
    def health():
        return jsonify(status="ok")
