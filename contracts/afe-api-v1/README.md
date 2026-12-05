# AFE API Contract v1 — Draft

**Status:** `DRAFT / NOT IMPLEMENTED / PRODUCTION NO-GO`  
**Owner:** Model A — Vantage / AFE governance and execution boundary  
**Date:** 2026-12-05

This is a transport-neutral event envelope shared across AFE components. It is not a live endpoint and does not claim that Vantage and OLA currently exchange this contract.

## Source compatibility findings

- Vantage `main` is explicitly classified in its README as a prototype. `afe_vantage.py` provides `Task`, `Detection`, `PipelineResult` and `Verdict`, but there is no shared FastAPI `/v1` API. Its `sandbox()` derives a deterministic number from SHA-256; it does not execute untrusted code in an isolated sandbox.
- OLA has a tenant-scoped evidence store. Its `EvidenceRecord` fields are `id`, `tenant_id`, `seq`, `record_type`, `payload_json`, `prev_hash` and `record_hash`. The envelope references these records; it does not replace OLA's DB schema.
- OLA's V5 evidence writer explicitly states that it is opt-in and not wired into the active runtime writer. This contract does not trigger a V4/V5 migration.
- OLA's current `app/human_gate.py` fails closed until OIDC identity, authoritative membership, step-up MFA, Ed25519 signing and atomic one-use nonce consumption are integrated. PR #368 is a candidate under test, not a production approval.

## Contract semantics

`decision.outcome` (`ALLOW`, `HUMAN_APPROVAL`, `BLOCK`, `UNKNOWN`), `verification.status` (`PASS`, `FAIL`, `UNKNOWN`, `NOT_ASSESSED`) and `execution.state` are separate dimensions. An `ALLOW` verdict does not issue a permit or authorize external effects. `VERIFIED` evidence does not prove truth and does not mean `ALLOW`.

`execution.state=AUTHORIZED` requires an exact action/resource, request digest, permit digest, policy digest, single-use nonce, issue/expiry time, idempotency key and permit reference. `CONSUMED`, `EXPIRED` and `REVOKED` retain the same binding so later events remain attributable to the permit that was issued; `PENDING` and `NOT_AUTHORIZED` cannot carry a permit reference. The permit must be cryptographically authenticated and rechecked at the final execution boundary. A Boolean approval field, caller-supplied actor, LLM output, risk score or envelope alone is insufficient.

`sandbox.assertion=SIMULATION_ONLY` is the only honest assertion for the current Vantage sandbox method. `ISOLATED_EXECUTION_VERIFIED` is reserved for a real isolated runtime with independent evidence.

## OLA mapping

| Envelope | OLA field |
|---|---|
| `tenant_id` | `EvidenceRecord.tenant_id` (resolved by authenticated context) |
| `evidence.records[].record_id` | `EvidenceRecord.id` |
| `evidence.records[].sequence` | `EvidenceRecord.seq` |
| `evidence.records[].record_type` | `EvidenceRecord.record_type` |
| `evidence.records[].record_hash_sha256` | `EvidenceRecord.record_hash` |
| `evidence.records[].previous_hash_sha256` | `EvidenceRecord.prev_hash` |

OLA's signed-approval JSON schema remains authoritative. `approval_ref` is only a pointer; it is not a replacement signature format. OLA's `VERIFIED` policy result must map to verification status, not to an AFE `ALLOW` decision.

## Vantage mapping

`Task` maps to `subject` only after a trusted adapter provides tenant/request identity. `PipelineResult.verdict` maps to `decision.outcome`. Current sandbox output maps only to `SIMULATION_ONLY`. The prototype detector score is heuristic, not a calibrated probability or independent authorization.

## Deployment boundary

No `/v1/events` endpoint, REST API or WebSocket stream is live under this draft. Do not configure Cockpit, agents, workers, payments or webhooks to call an assumed endpoint.

Implementation order: schema fixtures and validation; Vantage producer adapter; OLA evidence-reference adapter; cross-system tenant/replay/tamper/stale-policy tests; independently authenticated transport; final Execution Gate integration. Keep execution and financial side effects disabled until reviewed exact-head tests prove fail-closed behavior.

## Security invariants

- Resolve tenant identity from authenticated server-side context, never solely from a caller field.
- Reject unknown, malformed, expired, replayed and cross-tenant messages.
- Never put API keys, OAuth/OIDC tokens, private keys, payment secrets or raw credentials in event payloads.
- Hashes bind bytes; hashes alone do not authenticate the producer or prove truth.
- Events are immutable; corrections are new events linked to the prior event.
- Retries require tenant-scoped idempotency and replay protection.
- A policy decision never bypasses the separate Execution Gate.
- No arbitrary shell/code execution, uncontrolled network operation, transfer, payout, trade or payment action is authorized by this envelope.

See `afe-event-envelope-v1.schema.json` and `examples/gate-decision-simulation-only.json`.