import json
import sys

import pika

from harvester.mq import QUEUE, connect, declare_queues

conn = connect()
ch = conn.channel()
declare_queues(ch)

for name in sys.argv[1:] or ["requests"]:
    ch.basic_publish(
        exchange="",
        routing_key=QUEUE,
        body=json.dumps({"package": name}),
        properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
    )
    print("poslano:", name)

conn.close()
