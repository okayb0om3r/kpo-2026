import json
import logging
import os
import time
from threading import Thread


from common.db import transaction

REQUESTS = "payment.requests"
RESULTS = "payment.results"


def enqueue(db, event_id, destination, body):
    db.execute(
        "INSERT INTO outbox VALUES (?, ?, ?)",
        (event_id, destination, json.dumps(body)),
    )


def publish_pending(channel):
    import pika

    with transaction() as db:
        events = db.execute("SELECT * FROM outbox ORDER BY rowid LIMIT 20").fetchall()

    for event in events:
        # Publisher confirm precedes deletion. A crash here can cause redelivery.
        channel.basic_publish(
            exchange="",
            routing_key=event["destination"],
            body=event["body"].encode(),
            mandatory=True,
            properties=pika.BasicProperties(
                delivery_mode=2, content_type="application/json", message_id=event["id"]
            ),
        )
        with transaction(write=True) as db:
            db.execute("DELETE FROM outbox WHERE id = ?", (event["id"],))


def run(queue, handle):
    import pika

    while True:
        connection = None
        try:
            connection = pika.BlockingConnection(
                pika.URLParameters(os.environ["BROKER_URL"])
            )
            channel = connection.channel()
            for name in (REQUESTS, RESULTS):
                channel.queue_declare(queue=name, durable=True)
            channel.confirm_delivery()

            while True:
                publish_pending(channel)
                method, properties, body = channel.basic_get(queue, auto_ack=False)
                if method:
                    event = json.loads(body)
                    handle(properties.message_id, event)
                    # Acknowledge only after the handler has committed.
                    channel.basic_ack(method.delivery_tag)
                connection.process_data_events(time_limit=0.2)
        except Exception:
            logging.exception("Broker worker will reconnect")
        finally:
            if connection and connection.is_open:
                try:
                    connection.close()
                except Exception:
                    pass
        time.sleep(2)


def start_worker(queue, handle):
    Thread(target=run, args=(queue, handle), daemon=True).start()
