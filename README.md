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
BODY='{"event_id":"evt_done","call_id":"call_123","status":"completed","timestamp":"2024-01-15T10:30:00Z","metadata":{"provider":"example"}}'
T=$(date +%s)
V1=$(printf '%s.%s' "$T" "$BODY" | openssl dgst -sha256 -hmac 'local-dev-secret-change-me' -hex | sed 's/^.*= //')
curl -X POST http://localhost:8000/webhooks/calls \
  -H 'Content-Type: application/json' \
  -H 'X-Key-Id: local' \
  -H "X-Signature: t=$T,v1=$V1" \
  --data-binary "$BODY"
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
- **Webhook authentication:** signature verification runs over raw request bytes before JSON parsing. `X-Signature` is `t=<unix-seconds>,v1=<hex HMAC-SHA256>` over `<timestamp>.<raw-body>`; `X-Key-Id` selects an active secret. The timestamp tolerance is 300 seconds and request bodies are capped at 1 MiB.

Set `WEBHOOK_HMAC_SECRETS` to a JSON object of key IDs and secrets, for example `{"k2":"new-secret","k1":"old-secret"}`. During rotation, add the new key while retaining the old key, switch providers to the new key ID, then remove the old entry after confirmation. The Compose value `local-dev-secret-change-me` is for local development only; replace it for any deployed environment. Missing signatures, unknown key IDs, invalid signatures, and stale timestamps return `401`; an oversized body returns `413`; a validly signed invalid event returns `422` without persistence.

## Tests and migrations

```sh
python -m pytest -q
python -m alembic upgrade head
```

API and projector unit tests use SQLite. The PostgreSQL concurrency integration test runs when `TEST_DATABASE_URL` points to an isolated PostgreSQL test database. GitHub Actions provisions PostgreSQL 16, applies the migration, and runs the full suite.

The PostgreSQL model-based test compares every API write with an independent max-key reference model over generated interleavings, exact replays/conflicts, per-call IDs, offset/equal/future timestamps, metadata, and stored event counts. It runs 50 Hypothesis examples and is marked `slow`; run it with `TEST_DATABASE_URL=... python -m pytest tests/integration/test_model_based.py`.

Security tests cover rotation, stale/unknown/malformed/tampered signatures, missing headers, raw-byte fidelity, request-size limits, and validation after authentication. The local HTTP example uses OpenSSL to sign the exact bytes sent by curl.

## Known gaps

- No rate limiting, provider-specific timestamp sanity checks, dead-letter quarantine, retention/archival, or production observability/metrics.
- No multi-region or database failover configuration.
- Concurrency coverage is exercised in CI against PostgreSQL, but behavior under production-sized load still needs measurement.
- Provider event IDs are assumed immutable. A payload conflict is logged and the first accepted body wins.

## With more time

Move projection work to an outbox and queue partitioned by `call_id`. The database transaction would still durably deduplicate and append the event, while consumers use the same pure max-projector and can be scaled or replayed independently. Also confirm the `completed` versus `failed` tie-break with domain owners.
