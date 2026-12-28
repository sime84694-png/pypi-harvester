# PyPI Harvester

A small Python harvesting pipeline that discovers newly published PyPI packages, collects their metadata and file hashes through a RabbitMQ queue, and stores them in PostgreSQL. A second consumer, the typosquat detector, checks every new package name against a list of popular packages. Built as a learning project to practise crawler and message-queue patterns.

## How it works

    crawler --> exchange packages.fanout (fanout)
                  |
                  |-- queue packages ------------> worker ---> PostgreSQL (packages, files)
                  |                                  '-- rejected --> packages.dlx -> packages.dead
                  |
                  '-- queue packages.typosquat --> detector --> PostgreSQL (typosquat_checks, typosquat_findings)
                                                     '-- rejected --> packages.typosquat.dlx -> packages.typosquat.dead

1. The crawler reads PyPI's RSS feed of new packages and publishes one message per package to a fanout exchange.
2. The exchange copies every message into two queues, so the worker and the detector each get every message instead of sharing one queue.
3. The worker consumes its copies, calls the PyPI JSON API and stores package metadata and the SHA-256 hash of every released file.
4. The detector consumes its copies and compares each package name with the popular package list (see below).
5. Messages a consumer cannot process are rejected and routed to that consumer's own dead-letter queue instead of being lost.

## Design notes

- Polite crawling: identifying User-Agent, timeouts, retries with exponential backoff, respects Retry-After, and a delay between requests.
- Untrusted XML is parsed with defusedxml, which blocks entity-expansion ("XML bomb") attacks.
- Files are identified by SHA-256. Inserts are idempotent (ON CONFLICT), so redelivered messages never create duplicates.
- Packages that disappeared from PyPI (HTTP 404) are stored with status not_found, because removed packages are often malicious.
- Durable queues, persistent messages, manual acks and prefetch_count=1.
- A malformed ("poison") message cannot crash the worker or the detector.
- `declare_queues()` declares the whole topology, so the detector's queue exists (and collects messages) from the first crawler run, even before the detector has ever started.
- The queue `packages` and its dead-letter exchange are declared exactly as before the detector was added, because RabbitMQ refuses to redeclare a queue with different arguments.

## Typosquat detector

Typosquatting means publishing a package whose name is a small mistake away from a popular one (for example `reqeusts` instead of `requests`), hoping people install it by accident. The detector flags new names that look suspiciously close to one of the 5,000 most downloaded PyPI packages. It looks at package names only: nothing is downloaded, installed or run.

Names are first normalized as in PEP 503 (case-insensitive, runs of `-`, `_` and `.` become one `-`). A package that is itself on the popular list is never flagged. Three rules look for a similar popular package:

| Rule | What it looks for | Example |
|---|---|---|
| `edit_distance` | Damerau-Levenshtein distance (insert, delete, substitute, swap neighbours) up to a limit that depends on the shorter name: under 5 characters the rule is not applied, 5-8 characters allow 1, 9 or more allow 2 | `reqeusts` / `requests` |
| `lookalike` | Names that become equal after folding easily confused characters: `0`→`o`, `1`, `i` and `l` → `l`, `rn`→`m`, `vv`→`w` | `g00gle-auth` / `google-auth` |
| `affix` | A popular name plus or minus an affix from a closed list (prefixes `python-`, `py-`; suffixes `-dev`, `-python`, `-py`, `-lib`, `-official`), in both directions; the base name needs at least 4 characters | `requests-dev` / `requests`, `dateutil` / `python-dateutil` |

For `edit_distance` only popular names whose length is within the allowed distance are compared, so a very long name is never compared with any of them. The affix list is closed on purpose: accepting any prefix would flag every legitimate plugin such as `flask-cors`.

**Score.** `similarity_score(candidate, popular, rule)` in `harvester/scoring.py` returns 0-100 (written by the project owner). At the time of writing `edit_distance` is `100 - 200 * distance / length of the shorter name` (clamped to 0-100), `lookalike` is a fixed 95 and `affix` a fixed 60. A finding is kept if its score is at least `MIN_SCORE` (50, a provisional value) and at most 3 findings are kept per package. Example: `reqeusts` / `requests` scores 75.

**Results** go to two PostgreSQL tables, written in one transaction:

- `typosquat_checks (package PRIMARY KEY, checked_at)`: one row per checked package, flagged or not.
- `typosquat_findings (package, similar_to, rule, score, explanation, detected_at)`, unique on `(package, similar_to, rule)`.

Inserts use `ON CONFLICT DO NOTHING`, so a repeated message creates no duplicate and keeps the first timestamp. If the database connection drops, the detector reconnects once and repeats the write; if that fails too (or the error is anything else), the message is rejected into `packages.typosquat.dead`. There is no other message-level retry.

### Popular package list

The detector compares names with the 5,000 most downloaded PyPI packages, taken from [hugovk/top-pypi-packages](https://github.com/hugovk/top-pypi-packages) (a monthly dump of the most downloaded packages in the last 30 days, fetched from `https://hugovk.github.io/top-pypi-packages/top-pypi-packages.min.json`). According to its README, upstream builds the data from the public ClickHouse PyPI dataset (ClickPy); those terms were not checked.

**The list is not in this repository.** The upstream repository has no licence file and its README states no terms, so the right to redistribute the data is unclear. The local copy `harvester/data/top-pypi-packages.json` is therefore in `.gitignore` and has to be downloaded separately, before running the detector and before building the Docker image:

    python -m scripts.update_top_packages

The command keeps only the names, normalized and ordered by downloads, and records the date of the upstream snapshot. It is the only code that contacts that URL; run it again to refresh the list (upstream updates monthly). The detector and the tests never use the network.

If the file is missing, the detector exits immediately with a message naming this command. It does so before connecting to RabbitMQ, so no message is taken from the queue or dead-lettered. The Dockerfile copies `harvester/` from the working directory and `.dockerignore` does not exclude the list, so an image built without the file would make the detector exit with that message.

## Run locally

    cp .env.example .env
    docker compose up -d
    python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
    python -m scripts.update_top_packages
    python -m harvester.crawler
    python -m harvester.worker
    python -m harvester.detector

`scripts.update_top_packages` downloads the popular package list that the detector needs (see above); the worker does not need it. Without `RUN_FOREVER=1` the worker and the detector stop after 5 seconds without messages.

The new tables are created by `db/init.sql` only when the PostgreSQL volume is created. `init.sql` contains the same definitions as the migration, but this has not been tested on a fresh volume. For a database that already exists, run the migration (it is idempotent, so running it twice is safe):

    docker exec -i harvester-postgres psql -U harvester -d harvest -v ON_ERROR_STOP=1 < db/migrations/002_typosquat.sql

To try the detector on chosen names (`send.py` publishes to the same exchange as the crawler, so the worker also receives them):

    python -m harvester.send reqeusts numpy
    python -m harvester.detector

## Tests

    python -m pytest -v

223 tests that need no network, no database, no RabbitMQ and no downloaded popular list: external calls are replaced with fakes (monkeypatch), and the detector tests use an in-memory fake of the database that models the unique keys and rollback. The rule tests use a small hand-written list of well-known package names (`tests/conftest.py`), and a few of them run the real `similarity_score` on it. One test that checks the downloaded list is skipped when the file is absent.

## Run the workers in Kubernetes (kind)

The image reads its settings from environment variables, so the same image runs locally and in Kubernetes, and the worker and the detector use the same image with a different command. RabbitMQ and PostgreSQL stay in Docker Compose; the worker and the detector run as Deployments.

    kind create cluster --name harvester
    python -m scripts.update_top_packages    # the image is built from the working directory and must contain the popular list
    docker build -t harvester-worker:0.2 . && kind load docker-image harvester-worker:0.2 --name harvester
    kubectl create configmap harvester-config --from-literal=RABBITMQ_HOST=host.docker.internal --from-literal=POSTGRES_HOST=host.docker.internal --from-literal=POSTGRES_PORT=5434 --from-literal=RUN_FOREVER=1
    kubectl create secret generic harvester-secrets --from-env-file=.env
    kubectl apply -f k8s/worker-deployment.yaml
    kubectl apply -f k8s/detector-deployment.yaml
    kubectl scale deployment/harvester-worker --replicas=5

- Settings come from a ConfigMap, passwords from a Secret; neither is baked into the image.
- The container runs as a non-root user, with CPU and memory requests and limits.
- Deleting a pod shows self-healing; manual acks mean a message in progress is redelivered to another worker.
- The manifests use image tag `0.2`, which contains the detector. Build and load that image before applying them; with `imagePullPolicy: IfNotPresent` a node keeps whatever image it already has under the same tag.
- So far the detector has only been run locally (see below). The Kubernetes manifest for it has not been applied.

## First trial and limitations

First trial on real data (2026-12-28): the 39 packages from one crawler run went through the detector, and 77 older packages already in the `packages` table were checked read-only with the same function (nothing was written for them). Of these 116 real package names (one of them already on the popular list), 1 was flagged by `edit_distance` (two findings for the same package, score 71 each, one edit away from two different popular packages), and none by `lookalike` or `affix`. On manual review the flagged package was judged a probable false alarm. This is one data point, not an error rate.

Limitations:

- **Small sample.** 116 names are too few to estimate how often each rule fires, so `MIN_SCORE` and the length limits are not tuned on real data.
- **Names only.** The detector never looks at a package's contents, author or metadata, so it can only say that a name resembles a popular one, not that a package is harmful.
- **`lookalike` and `affix` have had no hit on real packages yet.** They are covered by tests with made-up names, and their scores (fixed values) are untested on real data.
- **Database reconnect tested only with a fake database.** The reconnect-once-and-retry logic has unit tests, but it has not been exercised against a real PostgreSQL restart.
- **The popular list has to be downloaded by hand** and is not refreshed automatically; the detector does not run without it. The first trial used the upstream snapshot dated 2026-12-01.
- Legitimate packages with names close to a popular package (plugins, forks, unrelated projects) can be flagged; deciding which findings matter is left to a human.
