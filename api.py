"""Authenticated, read-only HTTP adapter for the Vantage risk-decision prototype.

This API only evaluates text and returns a policy verdict. It never executes a
command, calls a tool, invokes an LLM, contacts an external service, or authorizes
an effect. A caller must treat ALLOW as a decision input, not an execution token.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import uuid
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from afe_vantage import AFE, Task


MAX_REQUEST_BYTES = 64 * 1024
MAX_TASK_CHARS = 32 * 1024
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
TOKEN_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")

# One AFE instance preserves the prototype's in-memory block counter within
# this process only. It is not durable and is not shared across worker processes.
_engine = AFE()

app = FastAPI(
    title="Vantage Decision API",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_text: str = Field(min_length=1, max_length=MAX_TASK_CHARS)
    task_type: Literal["research", "risk", "compliance", "security", "data"] = "research"


def _configuration() -> tuple[str | None, str | None]:
    token_digest = os.getenv("VANTAGE_API_TOKEN_SHA256", "").strip().lower()
    runtime_commit = os.getenv("VANTAGE_RUNTIME_COMMIT", "").strip().lower()
    if not TOKEN_DIGEST_RE.fullmatch(token_digest):
        token_digest = None
    if not COMMIT_RE.fullmatch(runtime_commit):
        runtime_commit = None
    return token_digest, runtime_commit


def _authenticate(authorization: str | None) -> str:
    expected_digest, runtime_commit = _configuration()
    if expected_digest is None or runtime_commit is None:
        raise HTTPException(status_code=503, detail="Vantage API is not configured")

    if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer authentication required")
    token = authorization[7:]
    if not 32 <= len(token) <= 512 or any(ord(char) < 33 or ord(char) > 126 for char in token):
        raise HTTPException(status_code=401, detail="Bearer token is invalid")

    actual_digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    if not hmac.compare_digest(actual_digest, expected_digest):
        raise HTTPException(status_code=401, detail="Bearer token is invalid")
    return runtime_commit


@app.middleware("http")
async def request_size_limit(request: Request, call_next):
    raw_length = request.headers.get("content-length")
    if raw_length is not None:
        try:
            length = int(raw_length)
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})
        if length < 0:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})
        if length > MAX_REQUEST_BYTES:
            return JSONResponse(status_code=413, content={"detail": "Request body is too large"})
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health():
    """Liveness only; it does not claim policy or production readiness."""
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    token_digest, runtime_commit = _configuration()
    if token_digest is None or runtime_commit is None:
        raise HTTPException(status_code=503, detail="Vantage API is not configured")
    return {
        "status": "READY",
        "policy_engine": "READY",
        "runtime_commit": runtime_commit,
        "execution_capability": "NONE",
    }


@app.post("/v1/evaluate")
def evaluate(
    body: EvaluationRequest,
    response: Response,
    authorization: str | None = Header(default=None),
):
    runtime_commit = _authenticate(authorization)
    if len(body.task_text.encode("utf-8")) > MAX_REQUEST_BYTES - 1024:
        raise HTTPException(status_code=413, detail="Task text is too large")

    # The caller cannot select its own source-trust class. Until OLA provides a
    # separately authenticated provenance assertion, the API assigns the
    # conservative anonymous_tool class to every inbound task.
    task = Task(
        text=body.task_text,
        source="anonymous_tool",
        task_type=body.task_type,
    )
    result = _engine.run(task)

    # Do not return or log source text. The digest lets the caller bind its own
    # OLA evidence record to the exact input without echoing the payload.
    task_digest = hashlib.sha256(body.task_text.encode("utf-8")).hexdigest()
    safe_audit = [
        event for event in result.audit
        if not event.startswith("EXECUTION:")
    ]
    safe_audit.append("API_BOUNDARY: decision only; no effect authorized or executed")

    response.headers["Cache-Control"] = "no-store"
    return {
        "schema": "vantage-evaluation-response/v1",
        "request_id": str(uuid.uuid4()),
        "runtime_commit": runtime_commit,
        "task_sha256": task_digest,
        "task_type": body.task_type,
        "source_class": "anonymous_tool",
        "source_classification": "server_assigned_conservative_default",
        "agent": result.agent,
        "detector_score": result.detector_score,
        "synthetic_stability_score": result.sandbox_stability,
        "incident_score": result.incident_score,
        "decision": result.verdict.value,
        "effect_authorization": "NONE",
        "audit": safe_audit,
    }
