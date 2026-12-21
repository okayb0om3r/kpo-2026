import uuid

from flask import Flask, abort, jsonify

from common.db import initialize, transaction
from common.events import REQUESTS, RESULTS, enqueue, start_worker
from common.http import amount, body, configure, user_id

app = Flask(__name__)
configure(app)
initialize("""
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK(amount > 0),
    description TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('NEW','FINISHED','CANCELLED')),
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id);
CREATE TABLE IF NOT EXISTS inbox (id TEXT PRIMARY KEY);
""")


@app.post("/orders")
def create_order():
    user = user_id()
    data = body()
    total = amount(data)
    description = data.get('description')
    if not isinstance(description, str) or not description.strip() or len(description) > 500:
        abort(400, description='description must contain 1–500 characters')
    order_id = str(uuid.uuid4())
    with transaction(write=True) as db:
        db.execute(
            "INSERT INTO orders(id,user_id,amount,description,status) VALUES (?,?,?,?,'NEW')",
            (order_id, user, total, description.strip()),
        )
        enqueue(db, order_id, REQUESTS, {
            "order_id": order_id, "user_id": user, "amount": total,
        })
        order = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    return jsonify(dict(order)), 202


@app.get("/orders")
def list_orders():
    user = user_id()
    with transaction() as db:
        rows = db.execute(
            "SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC,id", (user,)
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.get("/orders/<order_id>")
def get_order(order_id):
    user = user_id()
    with transaction() as db:
        row = db.execute(
            "SELECT * FROM orders WHERE id=? AND user_id=?", (order_id, user)
        ).fetchone()
    if row is None:
        abort(404, description="Order not found")
    return jsonify(dict(row))


def handle_result(event_id, event):
    with transaction(write=True) as db:
        inserted = db.execute("INSERT OR IGNORE INTO inbox VALUES (?)", (event_id,))
        if not inserted.rowcount:
            return
        db.execute(
            """UPDATE orders SET status=?,reason=?
               WHERE id=? AND user_id=? AND amount=? AND status='NEW'""",
            (event["status"], event["reason"], event["order_id"],
             event["user_id"], event["amount"]),
        )


start_worker(RESULTS, handle_result)
