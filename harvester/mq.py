import os
from pathlib import Path

import pika
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

QUEUE = "packages"


def connect() -> pika.BlockingConnection:
    """Otvori konekciju na RabbitMQ (lozinka iz .env)."""
    creds = pika.PlainCredentials("harvester", os.environ["RABBITMQ_PASSWORD"])
    return pika.BlockingConnection(pika.ConnectionParameters(os.getenv("RABBITMQ_HOST", "localhost"), 5672, credentials=creds))


DLX = "packages.dlx"
DEAD_QUEUE = "packages.dead"


def declare_queues(ch) -> None:
    """Glavni red s dead-letter postavkom: poruke koje worker odbije (nack) završe u packages.dead."""
    ch.exchange_declare(exchange=DLX, exchange_type="fanout", durable=True)
    ch.queue_declare(queue=DEAD_QUEUE, durable=True)
    ch.queue_bind(queue=DEAD_QUEUE, exchange=DLX)
    ch.queue_declare(queue=QUEUE, durable=True, arguments={"x-dead-letter-exchange": DLX})
