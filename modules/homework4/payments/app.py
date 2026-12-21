from flask import Flask, abort, jsonify

from common.db import initialize, transaction
from common.events import REQUESTS, RESULTS, enqueue, start_worker
from common.http import amount, body, configure, user_id

app = Flask(__name__)
configure(app)
initialize("""
CREATE TABLE IF NOT EXISTS accounts (
    user_id TEXT PRIMARY KEY,
    balance INTEGER NOT NULL CHECK(typeof(balance)='integer' AND balance >= 0)
);
CREATE TABLE IF NOT EXISTS inbox (
    order_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    reason TEXT
);
""")


@app.post("/accounts")
def create_account():
    user = user_id()
    with transaction(write=True) as db:
        inserted = db.execute(
            "INSERT OR IGNORE INTO accounts VALUES (?,0)", (user,)
        )
        if not inserted.rowcount:
            abort(409, description="Account already exists")
    return jsonify(user_id=user, balance=0), 201


@app.get("/accounts/balance")
def get_balance():
    user = user_id()
    with transaction() as db:
        row = db.execute("SELECT balance FROM accounts WHERE user_id=?", (user,)).fetchone()
    if row is None:
        abort(404, description="Account not found")
    return jsonify(user_id=user, balance=row["balance"])


@app.post("/accounts/top-up")
def top_up():
    user = user_id()
    value = amount(body())
    with transaction(write=True) as db:
        row = db.execute("SELECT balance FROM accounts WHERE user_id=?", (user,)).fetchone()
        if row is None:
            abort(404, description="Account not found")
        if row["balance"] > 2**63 - 1 - value:
            abort(400, description="Balance limit exceeded")
        db.execute("UPDATE accounts SET balance=balance+? WHERE user_id=?", (value, user))
        balance = row["balance"] + value
    return jsonify(user_id=user, balance=balance)


def handle_payment(event_id, event):
    order = event["order_id"]
    user = event["user_id"]
    total = event["amount"]
    with transaction(write=True) as db:
        previous = db.execute(
            "SELECT 1 FROM inbox WHERE order_id=? OR event_id=?", (order, event_id)
        ).fetchone()
        if previous:
            return

        updated = db.execute(
            "UPDATE accounts SET balance=balance-? WHERE user_id=? AND balance>=?",
            (total, user, total),
        )
        status, reason = "FINISHED", None
        if not updated.rowcount:
            exists = db.execute("SELECT 1 FROM accounts WHERE user_id=?", (user,)).fetchone()
            status = "CANCELLED"
            reason = "INSUFFICIENT_FUNDS" if exists else "ACCOUNT_NOT_FOUND"

        db.execute("INSERT INTO inbox VALUES (?,?,?,?)", (order, event_id, status, reason))
        enqueue(db, "result:" + order, RESULTS, {
            "order_id": order, "user_id": user, "amount": total,
            "status": status, "reason": reason,
        })


start_worker(REQUESTS, handle_payment)
