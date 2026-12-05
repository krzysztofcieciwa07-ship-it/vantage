"""Verify the Sigstore certificate Run Invocation URI against exact GitHub run metadata.

The verifier consumes the Sigstore bundle only after cosign has validated the
signature and certificate chain. It does not trust event fields embedded in
the downloaded artifact.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\\Z")
POSITIVE_INT_RE = re.compile(r"[1-9][0-9]*\\Z")
RUN_URI_PREFIX = "https://github.com/"


def _load_bundle(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if not raw or len(raw) > 2 * 1024 * 1024:
        raise ValueError("Sigstore bundle size is invalid")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Sigstore bundle must be an object")
    return data


def verify(bundle: dict[str, Any], repository: str, run_id: int, run_attempt: int) -> None:
    if not isinstance(repository, str) or not REPO_RE.fullmatch(repository):
        raise ValueError("invalid repository")
    if type(run_id) is not int or run_id < 1:
        raise ValueError("invalid run ID")
    if type(run_attempt) is not int or run_attempt < 1:
        raise ValueError("invalid run attempt")

    cert = bundle.get("verificationMaterial", {}).get("certificate")
    if not isinstance(cert, dict):
        raise ValueError("missing certificate in verified bundle")
    extensions = cert.get("extensions")
    if not isinstance(extensions, dict):
        raise ValueError("missing certificate extensions")
    invocation_uri = extensions.get("1.3.6.1.4.1.57264.1.21")
    if not isinstance(invocation_uri, str):
        raise ValueError("missing Fulcio Run Invocation URI")

    # Sigstore's GitHub Actions URI uses /actions/runs/<id>/attempts/<attempt>.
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
