"""Loopback-only HTTP transport for the AFE v1 event intake preview."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import logging
import math
import os
from pathlib import Path
import re
import socket
from typing import Any
from urllib.parse import urlsplit
import uuid

from .service import EventGateway, GatewayError


LOG = logging.getLogger("afe_gateway")
_EVENT_PATH = re.compile(r"^/v1/events/([0-9a-fA-F-]{36})$")
_DEFAULT_MAX_BODY = 256 * 1024


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_nonfinite(value: str) -> None:
    raise ValueError("non-finite JSON number is not permitted")


def _parse_finite_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number is not permitted")
    return parsed


class AFERequestHandler(BaseHTTPRequestHandler):
    gateway: EventGateway
    max_body_bytes = _DEFAULT_MAX_BODY
    server_version = "AFE-Event-Intake/0.1"
    sys_version = ""

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(10.0)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urlsplit(self.path).path
        if path == "/health":
            try:
                healthy = self.gateway.health_check()
            except Exception:
                healthy = False
            self._send_json(200 if healthy else 503, {"status": "ok" if healthy else "unavailable"})
            return

        match = _EVENT_PATH.fullmatch(path)
        if match is None:
            self._send_error_json(404, "NOT_FOUND", "route was not found")
            return
        request_id = str(uuid.uuid4())
        try:
            stored = self.gateway.read(self._bearer_token(), match.group(1))
        except GatewayError as exc:
            self._send_error_json(exc.status, exc.code, exc.message, request_id)
            return
        self._send_json(200, stored.as_dict(), request_id=request_id)

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        path = urlsplit(self.path).path
        if path != "/v1/events":
            self._send_error_json(404, "NOT_FOUND", "route was not found")
            return
        request_id = str(uuid.uuid4())
        try:
            token = self._bearer_token()
            # Authentication occurs before reading or parsing the event body.
            self.gateway.authenticate(token)
            if self.headers.get_all("Transfer-Encoding", []):
                raise GatewayError(400, "TRANSFER_ENCODING_NOT_SUPPORTED", "chunked request bodies are not accepted")
            if self.headers.get_all("Content-Length", []) == []:
                raise GatewayError(411, "CONTENT_LENGTH_REQUIRED", "Content-Length is required")
            if len(self.headers.get_all("Content-Length", [])) != 1:
                raise GatewayError(400, "AMBIGUOUS_CONTENT_LENGTH", "exactly one Content-Length header is required")
            if len(self.headers.get_all("Content-Type", [])) != 1:
                raise GatewayError(415, "AMBIGUOUS_CONTENT_TYPE", "exactly one Content-Type header is required")
            if self.headers.get_all("Expect", []):
                raise GatewayError(417, "EXPECTATION_NOT_SUPPORTED", "Expect headers are not supported")
            content_encoding_values = self.headers.get_all("Content-Encoding", [])
            if len(content_encoding_values) > 1:
                raise GatewayError(415, "AMBIGUOUS_CONTENT_ENCODING", "at most one Content-Encoding header is allowed")
            content_encoding = (content_encoding_values[0] if content_encoding_values else "identity").casefold()
            if content_encoding not in {"", "identity"}:
                raise GatewayError(415, "UNSUPPORTED_CONTENT_ENCODING", "compressed request bodies are not accepted")
            content_type = self.headers.get_content_type()
            if content_type != "application/json":
                raise GatewayError(415, "UNSUPPORTED_MEDIA_TYPE", "Content-Type must be application/json")
            length_raw = self.headers.get("Content-Length")
            if not length_raw or not re.fullmatch(r"[0-9]{1,9}", length_raw):
                raise GatewayError(400, "INVALID_CONTENT_LENGTH", "Content-Length is invalid")
            length = int(length_raw)
            if length < 1:
                raise GatewayError(400, "EMPTY_BODY", "event body is required")
            if length > self.max_body_bytes:
                raise GatewayError(413, "BODY_TOO_LARGE", "event body exceeds the configured limit")
            body = self.rfile.read(length)
            if len(body) != length:
                raise GatewayError(400, "INCOMPLETE_BODY", "event body was incomplete")
            try:
                text = body.decode("utf-8", errors="strict")
                event = json.loads(
                    text,
                    object_pairs_hook=_reject_duplicate_keys,
                    parse_constant=_reject_nonfinite,
                    parse_float=_parse_finite_float,
                )
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                raise GatewayError(400, "INVALID_JSON", "request body is not valid UTF-8 JSON") from exc
            idempotency_values = self.headers.get_all("Idempotency-Key", [])
            if len(idempotency_values) != 1:
                raise GatewayError(400, "IDEMPOTENCY_KEY_REQUIRED", "exactly one Idempotency-Key header is required")
            idempotency_key = idempotency_values[0]
            result = self.gateway.ingest(token, event, idempotency_key)
            payload = {
                "status": "duplicate" if result.duplicate else "stored",
                "event_id": result.event.event_id,
                "tenant_id": result.event.tenant_id,
                "content_sha256": result.event.content_sha256,
                "received_at": result.event.received_at,
            }
            self._send_json(result.status, payload, request_id=request_id)
        except GatewayError as exc:
            self._send_error_json(exc.status, exc.code, exc.message, request_id)
        except socket.timeout:
            self._send_error_json(408, "REQUEST_TIMEOUT", "request body was not received in time", request_id)
        except Exception:
            LOG.exception("event intake failed request_id=%s", request_id)
            self._send_error_json(500, "INTERNAL_ERROR", "request could not be processed", request_id)

    def do_PUT(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._send_error_json(405, "METHOD_NOT_ALLOWED", "only GET and POST are supported")

    def do_PATCH(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._send_error_json(405, "METHOD_NOT_ALLOWED", "only GET and POST are supported")

    def do_DELETE(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._send_error_json(405, "METHOD_NOT_ALLOWED", "only GET and POST are supported")

    def do_OPTIONS(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        self._send_error_json(405, "METHOD_NOT_ALLOWED", "only GET and POST are supported")

    def do_HEAD(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        body = json.dumps({"error": "METHOD_NOT_ALLOWED", "message": "only GET and POST are supported"}).encode()
        self.send_response(405)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Allow", "GET, POST")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _bearer_token(self) -> str | None:
        values = self.headers.get_all("Authorization", [])
        if len(values) != 1:
            return None
        value = values[0]
        if not value.startswith("Bearer "):
            return None
        token = value[7:]
        if not token or token.strip() != token:
            return None
        return token

    def _send_json(self, status: int, payload: dict[str, Any], *, request_id: str | None = None) -> None:
        body = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Connection", "close")
        if request_id:
            self.send_header("X-Request-ID", request_id)
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _send_error_json(self, status: int, code: str, message: str, request_id: str | None = None) -> None:
        self._send_json(status, {"error": code, "message": message}, request_id=request_id)

    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        # Do not log request targets, query strings, headers, bodies, or credentials.
        LOG.info(
            "client=%s method=%s path=%s status=%s bytes=%s",
            self.client_address[0], self.command, urlsplit(self.path).path, code, size,
        )

    def log_message(self, fmt: str, *args: Any) -> None:
        # Suppress BaseHTTPRequestHandler's default request-line logging.
        LOG.debug("http handler diagnostic suppressed")


def build_server(gateway: EventGateway, *, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise ValueError("host must be a numeric loopback address") from exc
    if address.version != 4 or not address.is_loopback:
        raise ValueError("event intake preview must bind to an IPv4 loopback address")

    handler = type("BoundAFERequestHandler", (AFERequestHandler,), {"gateway": gateway})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    server.request_queue_size = 64
    server.timeout = 1.0
    return server


def load_runtime() -> tuple[dict[str, Any], EventGateway]:
    root = Path(__file__).resolve().parents[1]
    schema_path = root / "contracts" / "afe-api-v1" / "afe-event-envelope-v1.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    raw_credentials = os.environ.get("AFE_API_CREDENTIALS_JSON", "")
    if not raw_credentials:
        raise RuntimeError("AFE_API_CREDENTIALS_JSON is required")
    credentials = json.loads(raw_credentials)
    db_path = os.environ.get("AFE_API_DB_PATH", "./data/afe-events.sqlite3")
    from .store import EventStore

    store = EventStore(db_path)
    return schema, EventGateway(schema, store, credentials)


def main() -> None:
    logging.basicConfig(level=os.environ.get("AFE_API_LOG_LEVEL", "INFO"))
    host = os.environ.get("AFE_API_HOST", "127.0.0.1")
    port = int(os.environ.get("AFE_API_PORT", "8765"))
    schema, gateway = load_runtime()
    server = build_server(gateway, host=host, port=port)
    LOG.warning("AFE event intake preview listening on loopback %s:%s; execution is disabled", host, port)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        LOG.info("shutdown requested")
    finally:
        # serve_forever runs on this thread; shutdown() from this same thread can deadlock.
        server.server_close()


if __name__ == "__main__":
    main()
