import os

import requests
from flask import Flask, Response, jsonify, request

from common.http import configure

app = Flask(__name__)
configure(app)


@app.route("/orders", methods=["GET", "POST"])
@app.route("/orders/<order_id>", methods=["GET"])
@app.route("/accounts", methods=["POST"])
@app.route("/accounts/balance", methods=["GET"])
@app.route("/accounts/top-up", methods=["POST"])
def proxy(order_id=None):
    service = "ORDERS_URL" if request.path.startswith("/orders") else "PAYMENTS_URL"
    headers = {
        name: request.headers[name]
        for name in ("X-User-Id", "Content-Type") if name in request.headers
    }
    try:
        result = requests.request(
            request.method, os.environ[service] + request.path,
            headers=headers, data=request.get_data(), params=request.args, timeout=5,
        )
    except requests.RequestException:
        return jsonify(error="Service unavailable"), 503
    return Response(result.content, result.status_code, content_type=result.headers.get("Content-Type"))
