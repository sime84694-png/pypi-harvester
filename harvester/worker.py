import json
import os
import time
from pathlib import Path

import httpx
import psycopg
from dotenv import load_dotenv

from harvester.crawler import fetch
from harvester.mq import QUEUE, connect, declare_queues

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_CONN = (
    f"host={os.getenv('POSTGRES_HOST', 'localhost')} port={os.getenv('POSTGRES_PORT', '5434')} dbname=harvest user=harvester "
    f"password={os.environ['POSTGRES_PASSWORD']}"
)


def get_metadata(name: str) -> dict | None:
    """Metapodaci paketa s PyPI JSON API-ja. None ako paket više ne postoji (404)."""
    try:
        data = json.loads(fetch(f"https://pypi.org/pypi/{name}/json"))
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 404:
            return None
        raise
    info = data["info"]
    return {
        "name": info["name"],
        "version": info["version"],
        "summary": info.get("summary"),
        "author": info.get("author"),
        "requires_python": info.get("requires_python"),
        "files": [
            {"sha256": f["digests"]["sha256"], "filename": f["filename"], "size": f["size"]}
            for f in data.get("urls", [])
        ],
    }


def save(db: psycopg.Connection, name: str, meta: dict | None) -> None:
    """Spremi paket i njegove datoteke. ON CONFLICT čini spremanje idempotentnim."""
    with db.transaction():
        if meta is None:
            db.execute(
                """INSERT INTO packages (name, status) VALUES (%s, 'not_found')
                   ON CONFLICT (name) DO UPDATE SET status = 'not_found', updated_at = now()""",
                (name,),
            )
            return
        db.execute(
            """INSERT INTO packages (name, version, summary, author, requires_python, status)
               VALUES (%(name)s, %(version)s, %(summary)s, %(author)s, %(requires_python)s, 'ok')
               ON CONFLICT (name) DO UPDATE SET
                 version = EXCLUDED.version, summary = EXCLUDED.summary, author = EXCLUDED.author,
                 requires_python = EXCLUDED.requires_python, status = 'ok', updated_at = now()""",
            meta,
        )
        for f in meta["files"]:
            db.execute(
                """INSERT INTO files (sha256, package, filename, size_bytes) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (sha256) DO NOTHING""",
                (f["sha256"], meta["name"], f["filename"], f["size"]),
            )


def process(db: psycopg.Connection, body: bytes) -> bool:
    """Obradi jednu poruku. Vraća True ako je uspjelo."""
    name = "?"
    try:
        name = json.loads(body)["package"]
        meta = get_metadata(name)
        save(db, name, meta)
        print(f"spremljeno: {name}" + ("" if meta else " (više ne postoji na PyPI-ju)"))
        return True
    except Exception as e:
        print(f"GREŠKA za {name}: {e}")
        return False
    finally:
        time.sleep(0.5)  # pristojno prema PyPI-ju


def main() -> None:
    db = psycopg.connect(DB_CONN, autocommit=True)
    conn = connect()
    ch = conn.channel()
    declare_queues(ch)
    ch.basic_qos(prefetch_count=1)
    done = 0
    for method, _props, body in ch.consume(QUEUE, inactivity_timeout=None if os.getenv("RUN_FOREVER") else 5):
        if method is None:  # 5 s bez novih poruka, red je prazan
            break
        if process(db, body):
            ch.basic_ack(method.delivery_tag)
        else:
            ch.basic_nack(method.delivery_tag, requeue=False)
        done += 1
    ch.cancel()
    conn.close()
    db.close()
    print(f"gotovo, obrađeno poruka: {done}")


if __name__ == "__main__":
    main()
