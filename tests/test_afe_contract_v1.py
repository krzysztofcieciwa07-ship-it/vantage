"""Contract tests for the shared AFE event envelope v1 draft."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker, ValidationError


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "contracts" / "afe-api-v1"
SCHEMA = json.loads((CONTRACT / "afe-event-envelope-v1.schema.json").read_text(encoding="utf-8"))
FIXTURE = json.loads(
    (CONTRACT / "examples" / "gate-decision-simulation-only.json").read_text(encoding="utf-8")
)
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())


def test_afe_event_schema_is_valid_draft_2020_12():
    Draft202012Validator.check_schema(SCHEMA)


def test_simulation_only_fixture_is_valid():
    VALIDATOR.validate(FIXTURE)


def test_unknown_event_type_is_rejected():
    event = copy.deepcopy(FIXTURE)
    event["event_type"] = "execution.magic"
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)


def test_tenant_scope_is_required():
    event = copy.deepcopy(FIXTURE)
    del event["tenant_id"]
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)


def test_producer_source_must_be_a_full_git_sha():
    event = copy.deepcopy(FIXTURE)
    event["producer"]["source_commit"] = "main"
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)


def test_identifiers_must_be_valid_uuids():
    event = copy.deepcopy(FIXTURE)
    event["event_id"] = "not-a-uuid"
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)


def test_non_authorized_execution_cannot_carry_a_permit_reference():
    event = copy.deepcopy(FIXTURE)
    event["execution"] = {"state": "PENDING", "permit_ref": "permit:123"}
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)


def _bound_permit(state):
    return {
        "state": state,
        "permit_ref": "permit:123",
        "action": "EXECUTE_PAID_ORDER",
        "resource_ref": "checkout-order:123",
        "request_digest_sha256": "a" * 64,
        "permit_digest_sha256": "b" * 64,
        "policy_digest_sha256": "c" * 64,
        "nonce": "4e8ce4a7-e12e-455e-bfad-6bb9866b4d63",
        "issued_at": "2026-12-05T20:30:00Z",
        "expires_at": "2026-12-05T20:35:00Z",
        "idempotency_key": "idempotency-key-123456",
    }


def test_authorized_execution_requires_complete_bound_permit():
    event = copy.deepcopy(FIXTURE)
    event["execution"] = {"state": "AUTHORIZED"}
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)

    event["execution"] = _bound_permit("AUTHORIZED")
    VALIDATOR.validate(event)


@pytest.mark.parametrize("state", ["CONSUMED", "EXPIRED", "REVOKED"])
def test_terminal_permit_states_retain_original_binding(state):
    event = copy.deepcopy(FIXTURE)
    event["execution"] = _bound_permit(state)
    VALIDATOR.validate(event)


def test_top_level_unknown_fields_are_rejected():
    event = copy.deepcopy(FIXTURE)
    event["private_key"] = "must-never-be-here"
    with pytest.raises(ValidationError):
        VALIDATOR.validate(event)
