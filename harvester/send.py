import json
import sys

import pika

from harvester.mq import EXCHANGE, connect, declare_queues


def main(names: list[str]) -> None:
    conn = connect()
    ch = conn.channel()
    declare_queues(ch)

    for name in names or ["requests"]:
        ch.basic_publish(
            exchange=EXCHANGE,
            routing_key="",
            body=json.dumps({"package": name}),
            properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
        )
        print("poslano:", name)

    conn.close()


if __name__ == "__main__":
    main(sys.argv[1:])
