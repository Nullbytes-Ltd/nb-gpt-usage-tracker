# Accepted architecture decisions

## ADR 001 · Separate provider facts from valuation

A billing bucket can span thousands of requests. Store it once at project-day granularity. Derive a second value from an exact model match and snapshot it on the event. This preserves price history and prevents unsupported per-chat billing claims. Project totals may have partial coverage.

## ADR 002 · Use a typed document ledger

Small local deployments benefit from a single portable primary key and transactional duplicate checks. Validate each payload in Python, store JSON with SQLAlchemy and avoid database-specific JSON queries. This requires full reads for analytics. Introduce indexed projections and migrations before larger deployments.

## ADR 003 · Use push adapters and an isolated simulator

External agents own credentials, timing and attribution. They submit metadata through REST. Generate mock data in memory and persist demo policies under a separate kind. This keeps private accounts outside the trust boundary and leaves gaps visible when a host lacks telemetry.

## ADR 004 · Alert on complete measured token usage

Subscription charges cannot be assigned reliably to each agent. Compare measured token totals across projects to one calendar budget per agent. Display excluded records and recompute on read. This can understate actual consumption when coverage is incomplete. Alerts are advisory.
