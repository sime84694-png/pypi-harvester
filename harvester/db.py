"""Spajanje na PostgreSQL (postavke iz okoline, čitaju se tek pri spajanju, ne pri importu)."""
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def dsn() -> str:
    return make_conninfo(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5434"),
        dbname="harvest",
        user="harvester",
        password=os.environ["POSTGRES_PASSWORD"],
    )


def connect() -> psycopg.Connection:
    """Nova veza s autocommitom (transakcije se otvaraju izričito s db.transaction())."""
    return psycopg.connect(dsn(), autocommit=True)


class ReconnectingDb:
    """Drži jednu vezu i otvara je tek kad zatreba. reset() je baca, pa sljedeći get() spaja ponovno."""

    def __init__(self, connect_fn=connect):
        self._connect = connect_fn
        self._conn = None

    def get(self):
        if self._conn is None:
            self._conn = self._connect()
        return self._conn

    def reset(self) -> None:
        conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass  # veza je ionako pokvarena

    close = reset
