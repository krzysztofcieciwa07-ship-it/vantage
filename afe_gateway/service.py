"""Authenticated event intake policy for the AFE v1 envelope.

This component records events only. It never schedules agents or executes effects.
"""
from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import hmac
import re
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from .store import EventStore, StoredEvent


_HEX_64 = re.compile(r"^[0-9a-f]{64}$")
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_MAX_CREDENTIALS = 128
_MAX_IDEMPOTENCY_LENGTH = 128
_MIN_IDEMPOTENCY_LENGTH = 16
_FORBIDDEN_EXECUTION_STATES = {"AUTHORIZED", "CONSUMED", "EXPIRED", "REVOKED"}
_FORBIDDEN_EVENT_PREFIXES = ("execution.",)
_FORBIDDEN_SECRET_KEYS = {
    "apikey",
    "accesstoken",
    "refreshtoken",
    "authorization",
    "bearertoken",
    "clientsecret",
    "credential",
    "credentials",
    "password",
    "privatekey",
    "secret",
    "secretkey",
    "signingkey",
    "token",
}


class GatewayError(Exception):
    """Expected request rejection with an HTTP-safe status and code."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TenantCredential:
    token_sha256: str
    tenant_id: str
    producer_system: str
    producer_component: str
    allowed_event_types: frozenset[str]


@dataclass(frozen=True)
class IntakeResult:
    status: int
    duplicate: bool
    event: StoredEvent


class EventGateway:
    """Validate producer identity, tenant scope, and safe event-intake policy."""

    def __init__(self, schema: dict[str, Any], store: EventStore, credentials: list[dict[str, Any]]):
        Draft202012Validator.check_schema(schema)
        self._validator = Draft202012Validator(schema, format_checker=FormatChecker())
        self._store = store
        self._credentials = self._parse_credentials(credentials)
        allowed_schema_types = set(schema["properties"]["event_type"]["enum"])
        for credential in self._credentials:
            if not credential.allowed_event_types <= allowed_schema_types:
                raise ValueError("credential contains event types not declared by the contract")
            if any(
                event_type.startswith(_FORBIDDEN_EVENT_PREFIXES)
                for event_type in credential.allowed_event_types
            ):
                raise ValueError("execution event types cannot be enabled on the intake API")

    @staticmethod
    def _parse_credentials(raw: list[dict[str, Any]]) -> tuple[TenantCredential, ...]:
        if not isinstance(raw, list) or not raw or len(raw) > _MAX_CREDENTIALS:
            raise ValueError("credential configuration must contain 1..128 entries")
        parsed: list[TenantCredential] = []
        seen_hashes: set[str] = set()
        required = {
            "token_sha256",
            "tenant_id",
            "producer_system",
            "producer_component",
            "allowed_event_types",
        }
        for entry in raw:
            if not isinstance(entry, dict) or set(entry) != required:
                raise ValueError("credential entry has missing or unknown fields")
            token_hash = entry["token_sha256"]
            tenant_id = entry["tenant_id"]
            producer_system = entry["producer_system"]
            producer_component = entry["producer_component"]
            event_types = entry["allowed_event_types"]
            if not isinstance(token_hash, str) or not _HEX_64.fullmatch(token_hash):
                raise ValueError("token_sha256 must be a lowercase SHA-256 digest")
            if token_hash in seen_hashes:
                raise ValueError("duplicate token hash in credential configuration")
            seen_hashes.add(token_hash)
            if not isinstance(tenant_id, str) or not _UUID.fullmatch(tenant_id):
                raise ValueError("credential tenant_id must be a UUID")
            if not isinstance(producer_system, str) or not producer_system.strip() or len(producer_system) > 64:
                raise ValueError("producer_system is invalid")
            if not isinstance(producer_component, str) or not producer_component.strip() or len(producer_component) > 96:
                raise ValueError("producer_component is invalid")
            if (
                not isinstance(event_types, list)
                or not event_types
                or any(not isinstance(item, str) or not item for item in event_types)
                or len(set(event_types)) != len(event_types)
            ):
                raise ValueError("allowed_event_types must be a non-empty unique string list")
            parsed.append(
                TenantCredential(
                    token_sha256=token_hash,
                    tenant_id=tenant_id,
                    producer_system=producer_system,
                    producer_component=producer_component,
                    allowed_event_types=frozenset(event_types),
                )
            )
        return tuple(parsed)

    def authenticate(self, bearer_token: str | None) -> TenantCredential:
        if not isinstance(bearer_token, str) or len(bearer_token) < 32 or len(bearer_token) > 512:
            raise GatewayError(401, "AUTHENTICATION_REQUIRED", "valid bearer authentication is required")
        supplied = hashlib.sha256(bearer_token.encode("utf-8")).hexdigest()
        match: TenantCredential | None = None
        # Evaluate every configured hash to avoid returning an index-dependent match time.
        for credential in self._credentials:
            if hmac.compare_digest(supplied, credential.token_sha256):
                match = credential
        if match is None:
            raise GatewayError(401, "AUTHENTICATION_FAILED", "bearer authentication failed")
        return match

    def ingest(self, bearer_token: str | None, event: Any, idempotency_key: str | None) -> IntakeResult:
        credential = self.authenticate(bearer_token)
        if not isinstance(event, dict):
            raise GatewayError(400, "INVALID_JSON_OBJECT", "event body must be a JSON object")
        if not isinstance(idempotency_key, str) or not (
            _MIN_IDEMPOTENCY_LENGTH <= len(idempotency_key) <= _MAX_IDEMPOTENCY_LENGTH
        ):
            raise GatewayError(400, "IDEMPOTENCY_KEY_REQUIRED", "Idempotency-Key must contain 16..128 characters")

        errors = sorted(self._validator.iter_errors(event), key=lambda error: list(error.absolute_path))
        if errors:
            first = errors[0]
            location = ".".join(str(part) for part in first.absolute_path) or "$"
            # Never include invalid data values in the response.
            raise GatewayError(422, "SCHEMA_VALIDATION_FAILED", f"event schema validation failed at {location}")

        if event["tenant_id"] != credential.tenant_id:
            raise GatewayError(403, "TENANT_SCOPE_MISMATCH", "event tenant does not match authenticated tenant")
        producer = event["producer"]
        if (
            producer["system"] != credential.producer_system
            or producer["component"] != credential.producer_component
        ):
            raise GatewayError(403, "PRODUCER_IDENTITY_MISMATCH", "event producer does not match authenticated producer")
        if event["event_type"] not in credential.allowed_event_types:
            raise GatewayError(403, "EVENT_TYPE_NOT_PERMITTED", "producer credential is not permitted to publish this event type")
        if event["event_type"].startswith(_FORBIDDEN_EVENT_PREFIXES):
            raise GatewayError(403, "EXECUTION_EVENTS_DISABLED", "execution events are not accepted by the intake API")

        execution = event.get("execution")
        if isinstance(execution, dict):
            if execution.get("state") in _FORBIDDEN_EXECUTION_STATES or execution.get("permit_ref"):
                raise GatewayError(403, "EXECUTION_PERMIT_NOT_ACCEPTED", "execution permits require a separate signed execution boundary")

        # Bound recursion before any recursive traversal of attacker-controlled JSON.
        self._check_payload_complexity(event)
        if self._contains_forbidden_secret_key(event):
            raise GatewayError(422, "SECRET_FIELD_REJECTED", "event contains a prohibited secret-bearing field")

        event_to_store = copy.deepcopy(event)
        self._redact_idempotency_fields(event_to_store, idempotency_key)
        if isinstance(event_to_store.get("subject"), dict) and not event_to_store["subject"]:
            event_to_store.pop("subject")
        if self._contains_string_value(event_to_store, idempotency_key):
            raise GatewayError(
                422,
                "RAW_IDEMPOTENCY_KEY_IN_BODY",
                "raw Idempotency-Key must not appear in event data",
            )

        try:
            stored, duplicate = self._store.append(
                tenant_id=credential.tenant_id,
                event=event_to_store,
                idempotency_key=idempotency_key,
            )
        except ValueError as exc:
            raise GatewayError(409, "IDEMPOTENCY_CONFLICT", str(exc)) from exc
        return IntakeResult(status=200 if duplicate else 201, duplicate=duplicate, event=stored)

    def read(self, bearer_token: str | None, event_id: str) -> StoredEvent:
        credential = self.authenticate(bearer_token)
        try:
            stored = self._store.get(credential.tenant_id, event_id)
        except KeyError as exc:
            # Do not reveal whether the ID exists for another tenant.
            raise GatewayError(404, "EVENT_NOT_FOUND", "event was not found") from exc
        return stored

    def health_check(self) -> bool:
        return self._store.health_check()

    @staticmethod
    def _redact_idempotency_fields(value: Any, expected_key: str) -> None:
        """Remove matching idempotency-key fields at every nesting level before persistence."""
        if isinstance(value, dict):
            for key in list(value):
                normalized = re.sub(r"[^a-z0-9]", "", str(key).casefold())
                if normalized == "idempotencykey":
                    claimed = value[key]
                    if not isinstance(claimed, str) or not hmac.compare_digest(claimed, expected_key):
                        raise GatewayError(
                            409,
                            "IDEMPOTENCY_KEY_MISMATCH",
                            "body Idempotency-Key does not match the request header",
                        )
                    del value[key]
                else:
                    EventGateway._redact_idempotency_fields(value[key], expected_key)
        elif isinstance(value, list):
            for item in value:
                EventGateway._redact_idempotency_fields(item, expected_key)

    @staticmethod
    def _contains_string_value(value: Any, needle: str) -> bool:
        """Detect any remaining occurrence of the raw request key before persistence."""
        if isinstance(value, str):
            return needle in value
        if isinstance(value, dict):
            return any(
                needle in str(key) or EventGateway._contains_string_value(child, needle)
                for key, child in value.items()
            )
        if isinstance(value, list):
            return any(EventGateway._contains_string_value(item, needle) for item in value)
        return False

    @staticmethod
    def _contains_forbidden_secret_key(value: Any) -> bool:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = re.sub(r"[^a-z0-9]", "", str(key).casefold())
                if normalized in _FORBIDDEN_SECRET_KEYS:
                    return True
                if EventGateway._contains_forbidden_secret_key(child):
                    return True
        elif isinstance(value, list):
            return any(EventGateway._contains_forbidden_secret_key(item) for item in value)
        return False

    @staticmethod
    def _check_payload_complexity(value: Any, *, max_depth: int = 16, max_nodes: int = 4096) -> None:
        stack: list[tuple[Any, int]] = [(value, 0)]
        nodes = 0
        while stack:
            current, depth = stack.pop()
            nodes += 1
            if nodes > max_nodes:
                raise GatewayError(413, "EVENT_TOO_COMPLEX", "event contains too many JSON values")
            if depth > max_depth:
                raise GatewayError(413, "EVENT_TOO_DEEP", "event JSON nesting exceeds the limit")
            if isinstance(current, dict):
                stack.extend((child, depth + 1) for child in current.values())
            elif isinstance(current, list):
                stack.extend((child, depth + 1) for child in current)
