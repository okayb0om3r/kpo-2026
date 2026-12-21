import importlib
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from common import db, events


class MarketTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.orders_db = Path(self.temp.name) / "orders.sqlite3"
        self.payments_db = Path(self.temp.name) / "payments.sqlite3"
        with patch.object(events, "start_worker"):
            with patch.object(db, "DB", self.orders_db):
                from orders import app as orders
                self.orders = importlib.reload(orders)
            with patch.object(db, "DB", self.payments_db):
                from payments import app as payments
                self.payments = importlib.reload(payments)
        self.headers = {"X-User-Id": "student"}

    def test_order_and_duplicate_delivery(self):
        with patch.object(db, "DB", self.orders_db):
            client = self.orders.app.test_client()
            response = client.post("/orders", json={"amount": 60, "description": "Кружка"},
                                   headers=self.headers)
            self.assertEqual(response.status_code, 202)
            order = response.json
            self.assertEqual(order["status"], "NEW")
            with db.transaction() as connection:
                event = connection.execute("SELECT * FROM outbox").fetchone()
            self.assertEqual(event["destination"], events.REQUESTS)

        with patch.object(db, "DB", self.payments_db):
            client = self.payments.app.test_client()
            self.assertEqual(client.post("/accounts", headers=self.headers).status_code, 201)
            client.post("/accounts/top-up", json={"amount": 100}, headers=self.headers)
            payload = json.loads(event["body"])
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda i: self.payments.handle_payment(str(i), payload), range(16)))
            balance = client.get("/accounts/balance", headers=self.headers).json
            self.assertEqual(balance["balance"], 40)
            with db.transaction() as connection:
                results = connection.execute("SELECT * FROM outbox").fetchall()
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM inbox").fetchone()[0], 1)
            self.assertEqual(len(results), 1)
            result = results[0]

        with patch.object(db, "DB", self.orders_db):
            payload = json.loads(result["body"])
            self.orders.handle_result(result["id"], payload)
            self.orders.handle_result(result["id"], payload)
            client = self.orders.app.test_client()
            self.assertEqual(client.get("/orders/" + order["id"], headers=self.headers).json["status"], "FINISHED")
            self.assertEqual(client.get("/orders/" + order["id"], headers={"X-User-Id": "other"}).status_code, 404)
            self.assertEqual(len(client.get("/orders", headers=self.headers).json), 1)

    def test_parallel_debits_and_top_ups(self):
        with patch.object(db, "DB", self.payments_db):
            client = self.payments.app.test_client()
            client.post("/accounts", headers=self.headers)
            client.post("/accounts/top-up", json={"amount": 100}, headers=self.headers)

            def operation(i):
                if i < 10:
                    with self.payments.app.test_client() as concurrent_client:
                        response = concurrent_client.post("/accounts/top-up", json={"amount": 10}, headers=self.headers)
                        self.assertEqual(response.status_code, 200)
                else:
                    order_id = str(i)
                    self.payments.handle_payment(order_id, {
                        "order_id": order_id, "user_id": "student", "amount": 20,
                    })

            with ThreadPoolExecutor(max_workers=12) as pool:
                list(pool.map(operation, range(30)))
            with db.transaction() as connection:
                paid = connection.execute("SELECT COUNT(*) FROM inbox WHERE status='FINISHED'").fetchone()[0]
                count = connection.execute("SELECT COUNT(*) FROM inbox").fetchone()[0]
            balance = client.get("/accounts/balance", headers=self.headers).json["balance"]
            self.assertEqual(count, 20)
            self.assertGreaterEqual(balance, 0)
            self.assertEqual(balance, 200 - paid * 20)

    def test_failed_payment_is_final_after_top_up(self):
        with patch.object(db, "DB", self.payments_db):
            payload = {"order_id": "one", "user_id": "student", "amount": 30}
            self.payments.handle_payment("one", payload)
            client = self.payments.app.test_client()
            client.post("/accounts", headers=self.headers)
            client.post("/accounts/top-up", json={"amount": 100}, headers=self.headers)
            self.payments.handle_payment("duplicate", payload)
            self.assertEqual(client.get("/accounts/balance", headers=self.headers).json["balance"], 100)
            with db.transaction() as connection:
                result = json.loads(connection.execute("SELECT body FROM outbox").fetchone()[0])
            self.assertEqual(result["status"], "CANCELLED")
            self.assertEqual(result["reason"], "ACCOUNT_NOT_FOUND")

    def test_outbox_failure_rolls_back_debit(self):
        with patch.object(db, "DB", self.payments_db):
            client = self.payments.app.test_client()
            client.post("/accounts", headers=self.headers)
            client.post("/accounts/top-up", json={"amount": 100}, headers=self.headers)
            payload = {"order_id": "retry", "user_id": "student", "amount": 70}
            with patch.object(self.payments, "enqueue", side_effect=RuntimeError("storage failure")):
                with self.assertRaises(RuntimeError):
                    self.payments.handle_payment("retry", payload)
            self.assertEqual(client.get("/accounts/balance", headers=self.headers).json["balance"], 100)
            self.payments.handle_payment("retry", payload)
            self.assertEqual(client.get("/accounts/balance", headers=self.headers).json["balance"], 30)
            failed = {"order_id": "expensive", "user_id": "student", "amount": 31}
            self.payments.handle_payment("expensive", failed)
            with db.transaction() as connection:
                row = connection.execute("SELECT status,reason FROM inbox WHERE order_id='expensive'").fetchone()
            self.assertEqual(tuple(row), ("CANCELLED", "INSUFFICIENT_FUNDS"))
            self.assertEqual(client.get("/accounts/balance", headers=self.headers).json["balance"], 30)
