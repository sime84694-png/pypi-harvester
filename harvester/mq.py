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

# Crawler objavljuje na fanout exchange, a svaki consumer ima vlastiti red vezan na njega.
EXCHANGE = "packages.fanout"
DETECTOR_QUEUE = "packages.typosquat"
DETECTOR_DLX = "packages.typosquat.dlx"
DETECTOR_DEAD_QUEUE = "packages.typosquat.dead"


def declare_queues(ch) -> None:
    """Cijela topologija: exchange, red workera i red detektora, svaki sa svojim dead-letter redom.

    Poruke koje worker odbije (nack) završe u packages.dead, a one koje odbije detektor u
    packages.typosquat.dead. Red `packages` i packages.dlx moraju ostati deklarirani
    identično kao prije, inače ih RabbitMQ odbija (PRECONDITION_FAILED)."""
    ch.exchange_declare(exchange=DLX, exchange_type="fanout", durable=True)
    ch.queue_declare(queue=DEAD_QUEUE, durable=True)
    ch.queue_bind(queue=DEAD_QUEUE, exchange=DLX)
    ch.queue_declare(queue=QUEUE, durable=True, arguments={"x-dead-letter-exchange": DLX})

    ch.exchange_declare(exchange=EXCHANGE, exchange_type="fanout", durable=True)
    ch.queue_bind(queue=QUEUE, exchange=EXCHANGE)

    ch.exchange_declare(exchange=DETECTOR_DLX, exchange_type="fanout", durable=True)
    ch.queue_declare(queue=DETECTOR_DEAD_QUEUE, durable=True)
    ch.queue_bind(queue=DETECTOR_DEAD_QUEUE, exchange=DETECTOR_DLX)
    ch.queue_declare(queue=DETECTOR_QUEUE, durable=True, arguments={"x-dead-letter-exchange": DETECTOR_DLX})
    ch.queue_bind(queue=DETECTOR_QUEUE, exchange=EXCHANGE)
