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

## Run the worker in Kubernetes (kind)

The worker image reads its settings from environment variables, so the same image runs locally and in Kubernetes. RabbitMQ and PostgreSQL stay in Docker Compose; the workers run as a Deployment.

    kind create cluster --name harvester
    docker build -t harvester-worker:0.1 . && kind load docker-image harvester-worker:0.1 --name harvester
    kubectl create configmap harvester-config --from-literal=RABBITMQ_HOST=host.docker.internal --from-literal=POSTGRES_HOST=host.docker.internal --from-literal=POSTGRES_PORT=5434 --from-literal=RUN_FOREVER=1
    kubectl create secret generic harvester-secrets --from-env-file=.env
    kubectl apply -f k8s/worker-deployment.yaml
    kubectl scale deployment/harvester-worker --replicas=5

- Settings come from a ConfigMap, passwords from a Secret; neither is baked into the image.
- The container runs as a non-root user, with CPU and memory requests and limits.
- Deleting a pod shows self-healing; manual acks mean a message in progress is redelivered to another worker.
