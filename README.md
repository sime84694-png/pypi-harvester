# PyPI Harvester

A small Python harvesting pipeline that discovers newly published PyPI packages, collects their metadata and file hashes through a RabbitMQ queue, and stores them in PostgreSQL. Built as a learning project to practise crawler and message-queue patterns.

## How it works

    crawler --(RabbitMQ queue: packages)--> worker --> PostgreSQL (packages, files)
                                              |
                                              '-- rejected messages --> packages.dead (dead-letter queue)

1. The crawler reads PyPI's RSS feed of new packages and publishes one message per package.
2. The worker consumes messages, calls the PyPI JSON API and stores package metadata and the SHA-256 hash of every released file.
3. Messages the worker cannot process are rejected and routed to a dead-letter queue instead of being lost.

## Design notes

- Polite crawling: identifying User-Agent, timeouts, retries with exponential backoff, respects Retry-After, and a delay between requests.
- Untrusted XML is parsed with defusedxml, which blocks entity-expansion ("XML bomb") attacks.
- Files are identified by SHA-256. Inserts are idempotent (ON CONFLICT), so redelivered messages never create duplicates.
- Packages that disappeared from PyPI (HTTP 404) are stored with status not_found, because removed packages are often malicious.
- Durable queues, persistent messages, manual acks and prefetch_count=1.
- A malformed ("poison") message cannot crash the worker.

## Run locally

    cp .env.example .env
    docker compose up -d
    python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
    python -m harvester.crawler
    python -m harvester.worker

## Tests

    python -m pytest -v

7 tests that need no network and no database: external calls are replaced with fakes (monkeypatch).
