# Call State Engine

A small FastAPI service that accepts telephony call status webhooks and exposes the current state of each call. The projection uses a max over a total order, so any delivery order and replay pattern converge to the same result. PostgreSQL stores the event history and a query-ready per-call state.

## Run locally

Requires Docker with Compose. Start API and PostgreSQL with one command:

```sh
docker compose up --build
```

API docs: http://localhost:8000/docs. PostgreSQL data persists in the `postgres_data` volume. Stop with `docker compose down` (add `-v` to remove persisted data).

## API

- `POST /webhooks/calls` (also available at legacy `/webhooks/call-status`) accepts `{ "event_id", "call_id", "status", "timestamp", "metadata" }`; returns `200` and a `duplicate` flag after the transaction commits.
- `GET /calls/{call_id}` returns the projected status, source event timestamp and ID, winning metadata, unique event count, and projection revision; returns `404` if no event is known.
- `GET /calls/{call_id}/events` returns the ordered event audit log with pagination.
- `GET /healthz` is liveness; `GET /readyz` checks database connectivity.
- `GET /health` returns a basic liveness response.

## Decisions

- **Duplicate delivery:** `event_id` is the primary key of the event ledger. Repeating an identical event is acknowledged with `duplicate: true` and does not mutate state. Reusing an ID with a different canonical payload logs a warning, keeps the first event, and returns `200` with `duplicate: true`.
- **Out-of-order delivery:** current state is selected by the maximum `(status rank, provider timestamp, event_id)`: `initiated=10 < ringing=20 < in-progress=30 < completed=failed=40`. This lexicographic order is deterministic and convergent across arrival order and replay. Within a rank, later provider timestamps win; equal timestamps use lexicographically greatest event ID.
- **Auditability:** insert into the event ledger and upsert per-call state in the same transaction. The database unique key resolves duplicate races, and a conditional state upsert serializes concurrent events for one call. Losing unique events remain in the audit ledger. `event_count` counts unique accepted events; `revision` increments only when the projection advances.
- **Terminal tie-break:** `completed` and `failed` share rank 40. The later provider timestamp wins, then lexicographically greatest event ID. This deterministic rule is an explicit product decision to revisit with provider/domain owners.
- **Validation:** reject unknown statuses, blank IDs, naive timestamps, and extra top-level fields.

## Tests

Run `python -m pytest`. Unit-level API tests use SQLite to avoid requiring a running PostgreSQL service; production/local compose uses PostgreSQL.

## Known gaps

For a production deployment, add schema migrations, webhook authentication/signature checks, rate limiting, structured observability, and concurrency-focused integration tests against PostgreSQL. The rank order is a product assumption; if a provider offers an authoritative sequence number, it should replace timestamp ordering within each rank.

## One improvement with more time

Add provider-specific signature verification and replay protection, including key rotation, before accepting webhooks.
