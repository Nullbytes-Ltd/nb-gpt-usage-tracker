# Architecture and initial schema

See [live telemetry](live.md) for v0.2.0 ingestion, collection scope and tiered pricing.

Agent or scheduler → validated FastAPI adapter → normalized event → versioned pricing → SQLAlchemy transaction → SQLite or PostgreSQL. Billing imports, subscription windows and budgets enter separate record kinds. The React client reads a consistent dashboard response, filters by project and groups in UTC. The server assesses budgets across projects. An execution is scoped to project and agent. A chat is scoped to project. Namespace identifiers at ingestion when upstream IDs collide.

The executable schema is declared in tracker/api.py. A fresh database is initialized on startup.

~~~sql
CREATE TABLE records (
  kind VARCHAR(24) NOT NULL,
  identity VARCHAR(700) NOT NULL,
  payload JSON NOT NULL,
  PRIMARY KEY (kind, identity)
);
~~~

| Kind | JSON-encoded identity | Payload and write behavior |
|---|---|---|
| event | [source,id] | Immutable Event plus estimate in USD nanos and registry version. Exact replay returns original. |
| charge | [project,day] | Charge, replace entire project day. |
| limit | [source,window] | Limit, reject older observations during sequential import. |
| budget / sample | agent | Budget, replace configuration. Sample is demo only. |

Use tracker/domain.py for payload contracts. No raw provider response is stored. One quality label applies to all present token counts in a record. Report only measurements if individual fields would require different quality labels. Never duplicate a record to fill gaps. Null means missing and explicit zero means observed or estimated zero. Total tokens require both input and output. A cached count is required for pricing. Reasoning is already part of output.

Pricing uses integer nanodollars per token. Multiply uncached input by input rate, cached input by cached rate and all output by output rate. Add the three products once. The registry selects the latest applicable UTC start date by exact model ID. Entries define comparison assumptions, including for historical traffic. Rates are never silently reapplied to stored events. Add a new dated entry and version to change prices.

The dashboard loads all records for a small workspace. Time controls cover 14 days, eight weeks or six months including the current partial period. Monetary fields use integer storage and JavaScript display arithmetic within safe integer range. Keep aggregate totals below 2^53 nanos. Serialize writes per identity. Concurrent insert conflicts may require retry. There is no data expiry or deletion API. Store opaque IDs, protect backups and rotate the bearer token by restarting the service.
