"""Verify the Sigstore certificate Run Invocation URI against exact run metadata.

Sigstore bundle v0.3 stores the certificate as verificationMaterial.certificate.rawBytes.
This module extracts the certificate extension from the DER certificate after Cosign
has authenticated the bundle. It intentionally does not trust event fields from the
artifact and fails closed on malformed or missing certificate material.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
from pathlib import Path
from typing import Any

REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\\Z")
POSITIVE_INT_RE = re.compile(r"[1-9][0-9]*\\Z")
RUN_URI_PREFIX = "https://github.com/"
RUN_INVOCATION_OID = "1.3.6.1.4.1.57264.1.21"


def _load_bundle(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if not raw or len(raw) > 2 * 1024 * 1024:
        raise ValueError("Sigstore bundle size is invalid")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Sigstore bundle must be an object")
    return data


def _certificate_der(bundle: dict[str, Any]) -> bytes:
    material = bundle.get("verificationMaterial")
    if not isinstance(material, dict):
        raise ValueError("missing verification material")
    certificate = material.get("certificate")
    if not isinstance(certificate, dict):
        raise ValueError("missing certificate in Sigstore bundle")
    raw_bytes = certificate.get("rawBytes")
    if not isinstance(raw_bytes, str) or not raw_bytes:
        raise ValueError("missing certificate rawBytes")
    try:
        der = base64.b64decode(raw_bytes, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("certificate rawBytes is not valid base64") from exc
    if not der or len(der) > 64 * 1024:
        raise ValueError("certificate DER size is invalid")
    return der


def _extract_run_invocation_uri(certificate_der: bytes) -> str:
    # OpenSSL parses the DER X.509 certificate and prints only the requested
    # extension. No shell is involved; input bytes are passed through stdin.
    try:
        result = subprocess.run(
            ["openssl", "x509", "-inform", "DER", "-noout", "-ext", RUN_INVOCATION_OID],
            input=certificate_der,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("unable to parse Sigstore X.509 certificate") from exc
    if result.returncode != 0:
        raise ValueError("invalid Sigstore X.509 certificate")
    output = result.stdout.decode("utf-8", "strict")
    marker = RUN_INVOCATION_OID + ":"
    if marker not in output:
        raise ValueError("missing Fulcio Run Invocation URI extension")
    value = output.split(marker, 1)[1].strip()
    if not value.startswith("URI:"):
        raise ValueError("Run Invocation extension is not a URI")
    uri = value[4:].strip()
    if not uri or "\\n" in uri or "\\r" in uri:
        raise ValueError("Run Invocation URI is malformed")
    return uri


def verify(bundle: dict[str, Any], repository: str, run_id: int, run_attempt: int) -> None:
    if not isinstance(repository, str) or not REPO_RE.fullmatch(repository):
        raise ValueError("invalid repository")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("invalid run ID")
    if type(run_attempt) is not int or run_attempt < 1:
        raise ValueError("invalid run attempt")

    cert_der = _certificate_der(bundle)
    invocation_uri = _extract_run_invocation_uri(cert_der)
    expected = f"{RUN_URI_PREFIX}{repository}/actions/runs/{run_id}/attempts/{run_attempt}"
    if invocation_uri != expected:
        raise ValueError("Fulcio Run Invocation URI mismatch")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--run-attempt", required=True)
    args = parser.parse_args()
    try:
        if not POSITIVE_INT_RE.fullmatch(args.run_id) or not POSITIVE_INT_RE.fullmatch(args.run_attempt):
            raise ValueError("run ID and attempt must be positive integers")
        bundle = _load_bundle(args.bundle)
        verify(bundle, args.repository, int(args.run_id), int(args.run_attempt))
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(1, f"BLOCKED: {exc}\\n")
    print("RUN_INVOCATION: PASS")


if __name__ == "__main__":
    main()
