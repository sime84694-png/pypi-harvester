"""Detektor typosquattinga: čita imena paketa iz vlastitog reda i sprema sumnjive nalaze u PostgreSQL.

Koristi samo imena paketa. Ništa se ne preuzima, ne instalira i ne pokreće.
"""
import json
import os
import sys

import psycopg

from harvester.db import ReconnectingDb
from harvester.mq import DETECTOR_QUEUE, connect, declare_queues
from harvester.similarity import normalize_name
from harvester.typosquat import Finding, Popular, PopularListMissing, check_package, default_popular

# Greške koje znače prekinutu ili neispravnu vezu; samo za njih ima smisla obnoviti vezu.
CONNECTION_ERRORS = (psycopg.OperationalError, psycopg.InterfaceError)


def save_findings(db: psycopg.Connection, package: str, findings: list[Finding]) -> None:
    """Zabilježi provjeru i nalaze u istoj transakciji. ON CONFLICT čini upis idempotentnim:
    ponovljena poruka ne stvara duplikate i ne mijenja prvi detected_at."""
    with db.transaction():
        db.execute(
            "INSERT INTO typosquat_checks (package) VALUES (%s) ON CONFLICT (package) DO NOTHING",
            (package,),
        )
        for f in findings:
            db.execute(
                """INSERT INTO typosquat_findings (package, similar_to, rule, score, explanation)
                   VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (package, similar_to, rule) DO NOTHING""",
                (f.package, f.similar_to, f.rule, f.score, f.explanation),
            )


def write_with_retry(database: ReconnectingDb, package: str, findings: list[Finding]) -> None:
    """Upiši nalaze; ako je veza s bazom prekinuta, jednom je obnovi i ponovi upis.
    Druga greška (ili bilo koja greška koja nije prekid veze) se baca dalje, pa poruka ide u DLQ."""
    for attempt in (1, 2):
        try:
            save_findings(database.get(), package, findings)
            return
        except CONNECTION_ERRORS as e:
            database.reset()
            if attempt == 2:
                raise
            print(f"veza s bazom prekinuta ({e}), obnavljam vezu i ponavljam upis")


def process(database: ReconnectingDb, body: bytes, popular: Popular | None = None) -> bool:
    """Obradi jednu poruku. Vraća True ako je uspjelo (poruka se potvrđuje), inače False (nack → DLQ)."""
    name = "?"
    try:
        name = normalize_name(json.loads(body)["package"])  # nevaljana poruka ili ime → greška → False
        findings = check_package(name, popular)
        write_with_retry(database, name, findings)
        print(f"provjereno: {name}" + (f" (sumnjivo: {len(findings)})" if findings else ""))
        return True
    except Exception as e:
        print(f"GREŠKA za {name}: {e}")
        return False


def main() -> None:
    # Popis se učitava prije spajanja na RabbitMQ: ako ga nema, detektor staje odmah
    # i nijedna poruka se ne uzima iz reda (pa ne može završiti ni u DLQ-u).
    try:
        popular = default_popular()
    except PopularListMissing as e:
        sys.exit(f"GREŠKA: {e}")
    database = ReconnectingDb()
    conn = connect()
    ch = conn.channel()
    declare_queues(ch)
    ch.basic_qos(prefetch_count=1)
    done = 0
    for method, _props, body in ch.consume(DETECTOR_QUEUE, inactivity_timeout=None if os.getenv("RUN_FOREVER") else 5):
        if method is None:  # 5 s bez novih poruka, red je prazan
            break
        if process(database, body, popular):
            ch.basic_ack(method.delivery_tag)
        else:
            ch.basic_nack(method.delivery_tag, requeue=False)
        done += 1
    ch.cancel()
    conn.close()
    database.close()
    print(f"gotovo, obrađeno poruka: {done}")


if __name__ == "__main__":
    main()
