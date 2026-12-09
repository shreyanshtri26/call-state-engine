# Call State Engine

Call State Engine accepts telephony status webhooks and serves the current state and event history for each call. The current-state projector takes a maximum over a total order, so distinct events converge under any delivery order and exact replay pattern.

## Start locally

Requires Docker with Compose and GNU Make if using the `make` shortcut.

```sh
docker compose up --build
```

Or run `make up`. The API waits for PostgreSQL, applies Alembic migrations, and listens on <http://localhost:8000>. Interactive API docs are at <http://localhost:8000/docs>. PostgreSQL data persists in a Compose volume; `docker compose down -v` removes it.

## API

Send a webhook:

```sh
curl -X POST http://localhost:8000/webhooks/calls \
  -H 'Content-Type: application/json' \
  -d '{"event_id":"evt_done","call_id":"call_123","status":"completed","timestamp":"2024-01-15T10:30:00Z","metadata":{"provider":"example"}}'
```

- `POST /webhooks/calls` returns `200` only after the event and projection commit. `/webhooks/call-status` remains as a compatibility alias.
- `GET /calls/{call_id}` returns the projected status, winning timestamp/event/metadata, accepted unique event count, and projection revision. Unknown calls return `404`.
- `GET /calls/{call_id}/events?limit=100&offset=0` returns the accepted event log in timestamp and event-ID order.
- `GET /healthz` is liveness; `GET /readyz` pings PostgreSQL and returns `503` while it is unavailable.

## Correctness decisions

- **Duplicates:** `event_id` is the primary key in the event log. `INSERT ... ON CONFLICT DO NOTHING` is the deduplication authority, including across service replicas. Replays do not touch the projection. The service hashes canonical JSON; if an ID is reused with a different payload, it logs a warning, preserves the first event, and responds with `duplicate: true`.
- **Ordering:** state is the maximum `(rank, provider timestamp, event_id)`, where `initiated=10 < ringing=20 < in-progress=30 < completed=failed=40`. Rank wins before timestamp; within one rank, later provider timestamps win; ties use lexicographically greatest event ID. Exact replays and any ordering of unique events converge to the same maximum.
- **Terminal tie-break:** `completed` and `failed` share rank. Later timestamp wins and equal timestamps use event ID. This is a deterministic product assumption that should be confirmed with telephony/domain owners.
- **Audit and transaction:** every unique event, including a losing/late event, remains in the append-only log. A single unit of work inserts the event and conditionally upserts state. The per-call upsert serializes concurrent updates in PostgreSQL. `event_count` counts unique events; `revision` changes only when the winning projection changes.
- **Boundaries:** request schemas and validation, stateless routes, orchestration services, repositories, transaction handling, and ORM models are separate. `app/domain` stays free of FastAPI and database imports; a test enforces that rule.
- **Validation:** unknown statuses, blank IDs, naive timestamps, and extra top-level fields are rejected before persistence.

## Tests and migrations

```sh
python -m pytest -q
python -m alembic upgrade head
```

API and projector unit tests use SQLite. The PostgreSQL concurrency integration test runs when `TEST_DATABASE_URL` points to an isolated PostgreSQL test database. GitHub Actions provisions PostgreSQL 16, applies the migration, and runs the full suite.

The PostgreSQL model-based test compares every API write with an independent max-key reference model over generated interleavings, exact replays/conflicts, per-call IDs, offset/equal/future timestamps, metadata, and stored event counts. It runs 50 Hypothesis examples and is marked `slow`; run it with `TEST_DATABASE_URL=... python -m pytest tests/integration/test_model_based.py`.

## Known gaps

- Webhook signature verification, shared-secret rotation, and request authentication are not implemented.
- No rate limiting, provider-specific timestamp sanity checks, dead-letter quarantine, retention/archival, or production observability/metrics.
- No multi-region or database failover configuration.
- Concurrency coverage is exercised in CI against PostgreSQL, but behavior under production-sized load still needs measurement.
- Provider event IDs are assumed immutable. A payload conflict is logged and the first accepted body wins.

## With more time

Move projection work to an outbox and queue partitioned by `call_id`. The database transaction would still durably deduplicate and append the event, while consumers use the same pure max-projector and can be scaled or replayed independently. Before that, add provider signature verification and confirm the `completed` versus `failed` tie-break with domain owners.
