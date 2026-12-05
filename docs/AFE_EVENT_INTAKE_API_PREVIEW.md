# AFE Event Intake API v1 — Draft Preview

**Status: DRAFT / LOCAL-STAGING PREVIEW / NOT PRODUCTION READY.** This service validates and stores selected AFE event envelopes. It is not an agent runner, decision authority, execution gate, payment service, or production event bus.

## Routes

- \`GET /health\` — returns only \`ok\` or \`unavailable\`.
- \`POST /v1/events\` — authenticated, tenant-scoped event intake. Requires \`Content-Type: application/json\`, a \`Bearer\` token, \`Content-Length\`, and \`Idempotency-Key\` (16–128 chars).
- \`GET /v1/events/{event_id}\` — authenticated, tenant-scoped event lookup. A record belonging to another tenant returns the same \`404\` as a missing record.

The body must validate against \`afe-event-envelope-v1.schema.json\`. The producer system/component and tenant are bound to the credential configuration, not trusted from the body. \`allowed_event_types\` is explicit per credential. The current intake API refuses \`execution.*\` events and any \`AUTHORIZED\`, \`CONSUMED\`, \`EXPIRED\` or \`REVOKED\` state / permit reference. No endpoint executes or queues anything.

## Credential configuration

\`AFE_API_CREDENTIALS_JSON\` is a JSON array, for example:

\`\`\`json
[
  {
    "token_sha256": "<64 lowercase hex characters: SHA-256 of a random bearer token>",
    "tenant_id": "<tenant UUID>",
    "producer_system": "Vantage",
    "producer_component": "VantageGate",
    "allowed_event_types": ["task.received", "gate.assessed", "decision.issued"]
  }
]
\`\`\`

Generate bearer tokens outside the repository and outside logs. Only their SHA-256 hashes belong in the environment configuration. Tokens must be generated with a cryptographically secure random generator and contain at least 32 characters. Never put tokens or raw secrets in the event payload or commit them to Git.

## Local run

\`\`\`bash
export AFE_API_CREDENTIALS_JSON='[...]'
export AFE_API_DB_PATH='./data/afe-events.sqlite3'
export AFE_API_HOST='127.0.0.1'
export AFE_API_PORT='8765'
python -m afe_gateway.server
\`\`\`

The service deliberately refuses non-loopback binds, rejects ambiguous framing, chunked/compressed bodies and unsupported expectation headers, applies a read timeout and has no built-in TLS termination. This keeps it a local/staging preview. A production deployment requires an independently reviewed TLS-terminating ingress, secrets manager, service identity, network policy, managed database with authenticated append-only evidence controls, backups, audit/retention policy, monitoring, rate limits, and incident-response procedures. Do not expose this preview directly to the network.

## Data and trust boundaries

The SQLite store uses WAL, full synchronous commits, a versioned schema, verified tenant-scoped uniqueness constraints, and update/delete triggers. Unknown or unversioned existing databases fail closed; this preview does not perform implicit migrations. The \`Idempotency-Key\` header is persisted only as a SHA-256 digest; it is not returned in receipts. If a body also carries \`subject.idempotency_key\`, the value must match the header and is removed before the event is persisted. File permissions are set to \`0600\`. These controls protect the normal application path only; SQLite triggers are not WORM/tamper-proof and do not replace OLA's PostgreSQL EvidenceRecord chain. The service stores an immutable canonical JSON representation in the application path, but an administrator who can modify the DB file can bypass local triggers.

An event's \`decision\`, \`verification\`, \`actor\` and \`sandbox\` fields are producer assertions. Intake authentication binds the API credential to one tenant and producer identity; it does not prove that the event is true, that a signature is valid, or that a sandbox was isolated. No hash-only claim is elevated to verified authorship. \`SIMULATION_ONLY\` is retained for the current Vantage SHA-256 score probe.

No tokens, private keys, payment credentials, passwords, bearer tokens or secret-bearing JSON fields are accepted. Producers must also redact secrets in free-text values; key-name filtering is not a content DLP engine.

## Limitations and gates before production

- No event bus, queue, WebSocket, Cockpit integration or Model B adapter is included.
- No production Postgres adapter or OLA evidence-chain append is included.
- No signature verifier, OIDC provider, human approval or Execution Gate is invoked.
- No agent execution, shell command, arbitrary code, external network call, payment, trade, transfer, payout or financial side effect is possible through these routes.
- No tenant creation or credential provisioning endpoint exists.
- CI tests cover schema validation, producer/tenant binding, idempotency, secret-field rejection, cross-tenant read/write, append-only triggers, and actual loopback HTTP request handling.

Production promotion requires independent security review, real Postgres integration tests, signed-producer verification, cross-tenant/replay/load tests, TLS ingress review, protected-main governance, backups and explicit operations approval.
