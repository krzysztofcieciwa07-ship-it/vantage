from __future__ import annotations

from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sqlite3
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from afe_gateway import EventGateway, EventStore, GatewayError
from afe_gateway.server import build_server


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "contracts/afe-api-v1/afe-event-envelope-v1.schema.json").read_text())
TENANT_A = "0ca5eaf2-e1dd-4f4a-9ad9-487a9fd3a1c8"
TENANT_B = "1ca5eaf2-e1dd-4f4a-9ad9-487a9fd3a1c8"
TOKEN_A = "a" * 48
TOKEN_B = "b" * 48


def _credential(token: str, tenant: str, system: str, component: str, events: list[str]) -> dict:
    return {
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "tenant_id": tenant,
        "producer_system": system,
        "producer_component": component,
        "allowed_event_types": events,
    }


def _credentials() -> list[dict]:
    return [
        _credential(TOKEN_A, TENANT_A, "Vantage", "VantageGate", ["task.received", "gate.assessed", "decision.issued", "sandbox.observed"]),
        _credential(TOKEN_B, TENANT_B, "OLA", "EvidenceAdapter", ["evidence.appended", "evidence.verified"]),
    ]


def _event(**overrides) -> dict:
    event = {
        "schema_version": "afe.event.v1",
        "event_id": str(uuid.uuid4()),
        "event_type": "decision.issued",
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "producer": {
            "system": "Vantage", "component": "VantageGate", "version": "test",
            "source_commit": "991445100a3ddfae85bef0d0f9f7680373658d5f",
        },
        "tenant_id": TENANT_A,
        "trace_id": uuid.uuid4().hex,
        "decision": {"gate": "vantage-prototype-policy", "outcome": "HUMAN_APPROVAL", "reason_codes": ["TEST_FIXTURE"]},
        "verification": {"status": "NOT_ASSESSED", "verifier": "none"},
        "execution": {"state": "NOT_AUTHORIZED"},
        "sandbox": {"assertion": "SIMULATION_ONLY"},
        "payload": {"fixture": True},
    }
    event.update(overrides)
    return event


@pytest.fixture
def runtime(tmp_path):
    store = EventStore(tmp_path / "events.sqlite3")
    gateway = EventGateway(SCHEMA, store, _credentials())
    return store, gateway


def test_contract_and_store_schema_are_valid(runtime):
    Draft202012Validator.check_schema(SCHEMA)
    assert runtime[0].health_check() is True


def test_authenticated_identity_binds_tenant_producer_and_event_allowlist(runtime):
    _store, gateway = runtime
    assert gateway.authenticate(TOKEN_A).tenant_id == TENANT_A
    with pytest.raises(GatewayError, match="tenant"):
        gateway.ingest(TOKEN_A, _event(tenant_id=TENANT_B), "idempotency-key-0001")
    wrong_producer = _event(producer={
        "system": "OLA", "component": "EvidenceAdapter", "version": "test",
        "source_commit": "991445100a3ddfae85bef0d0f9f7680373658d5f",
    })
    with pytest.raises(GatewayError, match="producer"):
        gateway.ingest(TOKEN_A, wrong_producer, "idempotency-key-0002")
    with pytest.raises(GatewayError) as exc:
        gateway.authenticate("short")
    assert exc.value.status == 401


def test_idempotency_is_tenant_scoped_and_conflicts_on_changed_payload(runtime):
    _store, gateway = runtime
    item = _event()
    first = gateway.ingest(TOKEN_A, item, "idempotency-key-0003")
    second = gateway.ingest(TOKEN_A, item, "idempotency-key-0003")
    assert first.status == 201 and second.status == 200 and second.duplicate
    changed = _event(event_id=item["event_id"], payload={"different": True})
    with pytest.raises(GatewayError) as exc:
        gateway.ingest(TOKEN_A, changed, "idempotency-key-0003")
    assert exc.value.status == 409
    with pytest.raises(GatewayError) as exc:
        gateway.read(TOKEN_B, item["event_id"])
    assert exc.value.status == 404


def test_concurrent_retry_creates_one_record(runtime):
    _store, gateway = runtime
    item = _event()
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: gateway.ingest(TOKEN_A, item, "concurrent-idempotency-key-001"), range(12)))
    assert sum(not row.duplicate for row in results) == 1
    assert sum(row.duplicate for row in results) == 11


def test_execution_permits_execution_events_and_secrets_are_rejected(runtime):
    _store, gateway = runtime
    with pytest.raises(GatewayError):
        gateway.ingest(TOKEN_A, _event(event_type="execution.permit.issued"), "idempotency-key-0004")
    permit_event = _event(execution={
        "state": "AUTHORIZED", "permit_ref": "permit:test", "action": "EXECUTE_PAID_ORDER",
        "resource_ref": "order:test", "request_digest_sha256": "a" * 64,
        "permit_digest_sha256": "b" * 64, "policy_digest_sha256": "c" * 64,
        "nonce": str(uuid.uuid4()), "issued_at": "2026-12-05T20:30:00Z",
        "expires_at": "2026-12-05T20:35:00Z", "idempotency_key": "event-side-effect-key-0001",
    })
    with pytest.raises(GatewayError) as exc:
        gateway.ingest(TOKEN_A, permit_event, "idempotency-key-0005")
    assert exc.value.code == "EXECUTION_PERMIT_NOT_ACCEPTED"
    with pytest.raises(GatewayError) as exc:
        gateway.ingest(TOKEN_A, _event(payload={"private_key": "redacted"}), "idempotency-key-0006")
    assert exc.value.code == "SECRET_FIELD_REJECTED"


def test_raw_idempotency_values_are_never_persisted(runtime):
    store, gateway = runtime
    raw = "sensitive-body-idempotency-key-0007"
    event = _event(
        subject={"idempotency_key": raw, "task_id": str(uuid.uuid4())},
        execution={"state": "NOT_AUTHORIZED", "idempotency_key": raw},
    )
    result = gateway.ingest(TOKEN_A, event, raw)
    persisted = json.loads(result.event.event_json)
    assert "idempotency_key" not in persisted["subject"]
    assert "idempotency_key" not in persisted["execution"]
    assert raw not in result.event.event_json
    assert result.event.idempotency_key_sha256 == hashlib.sha256(raw.encode()).hexdigest()
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("SELECT idempotency_key_sha256 FROM afe_events").fetchone()[0] == hashlib.sha256(raw.encode()).hexdigest()


def test_raw_idempotency_key_in_free_text_is_rejected_before_persistence(runtime):
    store, gateway = runtime
    raw = "sensitive-free-text-idempotency-key-0008"
    event = _event(payload={"note": f"request key was {raw}"})
    with pytest.raises(GatewayError) as exc:
        gateway.ingest(TOKEN_A, event, raw)
    assert exc.value.code == "RAW_IDEMPOTENCY_KEY_IN_BODY"
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM afe_events").fetchone()[0] == 0


def test_deep_json_is_rejected_before_recursive_secret_scan(runtime):
    _store, gateway = runtime
    nested = {}
    cursor = nested
    for _ in range(20):
        cursor["layer"] = {}
        cursor = cursor["layer"]
    event = _event(payload=nested)
    with pytest.raises(GatewayError) as exc:
        gateway.ingest(TOKEN_A, event, "deep-json-idempotency-key-001")
    assert exc.value.code == "EVENT_TOO_DEEP"


def test_store_is_append_only_and_file_is_private(runtime):
    store, gateway = runtime
    gateway.ingest(TOKEN_A, _event(), "idempotency-key-0008")
    with sqlite3.connect(store.path) as conn:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("UPDATE afe_events SET event_type='task.received'")
        conn.rollback()
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            conn.execute("DELETE FROM afe_events")
        conn.rollback()
    assert (store.path.stat().st_mode & 0o777) == 0o600


def test_http_loopback_post_duplicate_get_health_and_cross_tenant(tmp_path):
    gateway = EventGateway(SCHEMA, EventStore(tmp_path / "http.sqlite3"), _credentials())
    server = build_server(gateway, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    host, port = server.server_address
    base = f"http://{host}:{port}"
    try:
        with urllib.request.urlopen(base + "/health", timeout=3) as response:
            assert response.status == 200 and json.loads(response.read()) == {"status": "ok"}
        item = _event()
        body = json.dumps(item).encode()
        headers = {"Authorization": f"Bearer {TOKEN_A}", "Content-Type": "application/json", "Idempotency-Key": "http-idempotency-key-001"}
        request = urllib.request.Request(base + "/v1/events", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=3) as response:
            first = json.loads(response.read())
            assert response.status == 201 and first["status"] == "stored"
        request = urllib.request.Request(base + "/v1/events", data=body, headers=headers, method="POST")
        with urllib.request.urlopen(request, timeout=3) as response:
            assert response.status == 200 and json.loads(response.read())["status"] == "duplicate"
        get = urllib.request.Request(base + "/v1/events/" + item["event_id"], headers={"Authorization": f"Bearer {TOKEN_A}"})
        with urllib.request.urlopen(get, timeout=3) as response:
            assert json.loads(response.read())["event"]["event_id"] == item["event_id"]
        cross = urllib.request.Request(base + "/v1/events/" + item["event_id"], headers={"Authorization": f"Bearer {TOKEN_B}"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(cross, timeout=3)
        assert exc.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_http_rejects_duplicate_json_keys_and_mutating_methods(tmp_path):
    gateway = EventGateway(SCHEMA, EventStore(tmp_path / "http-strict.sqlite3"), _credentials())
    server = build_server(gateway, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    host, port = server.server_address
    base = f"http://{host}:{port}"
    try:
        raw = b'{"a":1,"a":2}'
        request = urllib.request.Request(base + "/v1/events", data=raw, headers={
            "Authorization": f"Bearer {TOKEN_A}", "Content-Type": "application/json",
            "Idempotency-Key": "duplicate-json-key-0001",
        }, method="POST")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(request, timeout=3)
        assert exc.value.code == 400
        delete = urllib.request.Request(base + "/v1/events", method="DELETE")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(delete, timeout=3)
        assert exc.value.code == 405
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)


def test_server_refuses_non_loopback_bind(runtime):
    with pytest.raises(ValueError, match="loopback"):
        build_server(runtime[1], host="0.0.0.0", port=0)


def test_http_rejects_exponent_overflow_as_invalid_json(tmp_path):
    gateway = EventGateway(SCHEMA, EventStore(tmp_path / "http-overflow.sqlite3"), _credentials())
    server = build_server(gateway, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    host, port = server.server_address
    base = f"http://{host}:{port}"
    try:
        raw = b'{"value":1e999}'
        request = urllib.request.Request(base + "/v1/events", data=raw, headers={
            "Authorization": f"Bearer {TOKEN_A}", "Content-Type": "application/json",
            "Idempotency-Key": "overflow-json-number-0001",
        }, method="POST")
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(request, timeout=3)
        assert exc.value.code == 400
        assert json.loads(exc.value.read())["error"] == "INVALID_JSON"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
