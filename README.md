# Call State Service

A small FastAPI service that accepts telephony call status webhooks and exposes the latest known state of each call. PostgreSQL stores both the immutable accepted event history and a query-ready state projection.

## Run locally

Requires Docker with Compose. Start API and PostgreSQL with one command:

```sh
docker compose up --build
```

API docs: http://localhost:8000/docs. PostgreSQL data persists in the `postgres_data` volume. Stop with `docker compose down` (add `-v` to remove persisted data).

## API

- `POST /webhooks/call-status` accepts `{ "event_id", "call_id", "status", "timestamp", "metadata" }`; returns `202` and a `duplicate` flag.
- `GET /calls/{call_id}` returns the latest status, source event timestamp and ID, and a revision; returns `404` if no event is known.
- `GET /health` returns a basic liveness response.

## Decisions

- **Duplicate delivery:** `event_id` is the primary key of the event ledger. Repeating an identical event is acknowledged with `duplicate: true` and does not mutate state. Reusing an ID with different call, status, or timestamp returns `409`.
- **Out-of-order delivery:** current state is selected by the greatest provider timestamp, regardless of arrival order. Equal timestamps use lexicographically greatest `event_id` as a deterministic tie-breaker. Thus a late `in-progress` event cannot regress a `completed` state with a later timestamp.
- **Auditability:** keep the event ledger and a materialized per-call state in the same transaction. `revision` increments only when the projection advances.
- **Status sequence:** timestamps define recency. Status rank alone does not override a later timestamp; terminal transitions with the later provider timestamp win.
- **Validation:** reject unknown statuses, blank IDs, naive timestamps, and extra top-level fields.

## Tests

Run `python -m pytest`. Unit-level API tests use SQLite to avoid requiring a running PostgreSQL service; production/local compose uses PostgreSQL.

## Known gaps

For a production deployment, add schema migrations, webhook authentication/signature checks, rate limiting, structured observability, and concurrency-focused integration tests against PostgreSQL. The current timestamp tie-break is deterministic but cannot infer causal order when provider timestamps are identical; an explicit provider sequence/version would be better if available.

## One improvement with more time

Add provider-specific signature verification and replay protection, including key rotation, before accepting webhooks.
