import json
import time

import httpx
import pika
from defusedxml import ElementTree as ET

from harvester.mq import EXCHANGE, connect, declare_queues

FEED_URL = "https://pypi.org/rss/packages.xml"
HEADERS = {"User-Agent": "harvester-learning-project/0.1 (+https://github.com/sime84694-png)"}
RETRY_STATUS = {429, 500, 502, 503, 504}


def fetch(url: str, attempts: int = 3) -> str:
    """Dohvati URL pristojno: identificiraj se, imaj timeout i ponovi pokušaj kod privremenih grešaka."""
    for i in range(attempts):
        try:
            r = httpx.get(url, headers=HEADERS, timeout=10, follow_redirects=True)
        except httpx.TransportError as e:
            print(f"mrežna greška ({e}), novi pokušaj za {2 ** i}s")
            time.sleep(2 ** i)
            continue
        if r.status_code == 200:
            return r.text
        if r.status_code in RETRY_STATUS:
            wait = int(r.headers.get("Retry-After", 2 ** i))
            print(f"status {r.status_code}, čekam {wait}s")
            time.sleep(wait)
            continue
        r.raise_for_status()
    raise RuntimeError(f"Ne mogu dohvatiti {url} nakon {attempts} pokušaja")


def parse_feed(xml_text: str) -> list[dict]:
    """Iz RSS feeda izvuci ime paketa, link i datum objave."""
    root = ET.fromstring(xml_text)
    items = []
    for item in root.iter("item"):
        link = item.findtext("link", "")
        items.append({
            "package": link.rstrip("/").split("/")[-1],
            "link": link,
            "published": item.findtext("pubDate", ""),
        })
    return items


def main() -> None:
    items = parse_feed(fetch(FEED_URL))
    conn = connect()
    ch = conn.channel()
    declare_queues(ch)
    for item in items:
        ch.basic_publish(
            exchange=EXCHANGE,
            routing_key="",
            body=json.dumps(item),
            properties=pika.BasicProperties(delivery_mode=pika.DeliveryMode.Persistent),
        )
    conn.close()
    print(f"poslano u red: {len(items)} paketa, npr. {[i['package'] for i in items[:3]]}")


if __name__ == "__main__":
    main()
