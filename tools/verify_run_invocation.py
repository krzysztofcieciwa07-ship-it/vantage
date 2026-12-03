#!/usr/bin/env python3
"""Bind a Cosign-verified Fulcio certificate to one exact GitHub Actions run.

This parser is intentionally not a certificate-chain or Rekor verifier.
Call it only after Cosign verifies the SAME signed blob and bundle against
an exact workflow identity and the GitHub Actions OIDC issuer.
"""
import argparse
import base64
import binascii
import json
from pathlib import Path
import re
import sys

from cryptography import x509
from cryptography.x509.oid import ObjectIdentifier

RUN_INVOCATION_OID = ObjectIdentifier("1.3.6.1.4.1.57264.1.21")
REPOSITORY_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")


def der_utf8_string(data):
    """Parse exactly one canonical DER UTF8String with no trailing bytes."""
    if not isinstance(data, bytes) or len(data) < 2 or data[0] != 0x0C:
        raise ValueError("run invocation extension is not DER UTF8String")

    length = data[1]
    offset = 2
    if length & 0x80:
        count = length & 0x7F
        if not 1 <= count <= 4 or len(data) < offset + count:
            raise ValueError("invalid DER string length")
        length_bytes = data[offset:offset + count]
        if length_bytes[0] == 0:
            raise ValueError("noncanonical DER length")
        length = int.from_bytes(length_bytes, "big")
        if length < 128:
            raise ValueError("noncanonical DER long length")
        offset += count

    if length == 0 or offset + length != len(data):
        raise ValueError("DER string length mismatch")
    return data[offset:].decode("utf-8", errors="strict")


def _certificate_der(bundle):
    if not isinstance(bundle, dict):
        raise ValueError("Sigstore bundle must be an object")
    verification_material = bundle.get("verificationMaterial")
    if not isinstance(verification_material, dict):
        raise ValueError("missing verification material")

    certificate = verification_material.get("certificate")
    raw = certificate.get("rawBytes") if isinstance(certificate, dict) else None

    chain = verification_material.get("x509CertificateChain")
    if chain is not None:
        certificates = chain.get("certificates") if isinstance(chain, dict) else None
        if not isinstance(certificates, list) or not certificates or not isinstance(certificates[0], dict):
            raise ValueError("invalid X.509 certificate chain")
        chain_raw = certificates[0].get("rawBytes")
        if raw is not None and raw != chain_raw:
            raise ValueError("ambiguous signing certificates in bundle")
        raw = chain_raw

    if not isinstance(raw, str) or not raw:
        raise ValueError("missing signing certificate")
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid signing certificate encoding") from exc


def verify(bundle, repository, run_id, attempt):
    if not isinstance(repository, str) or not REPOSITORY_PATTERN.fullmatch(repository):
        raise ValueError("invalid expected repository")
    if type(run_id) is not int or run_id < 1 or type(attempt) is not int or attempt < 1:
        raise ValueError("invalid expected run or attempt")

    # Preserve structural bundle errors as specific fail-closed diagnostics.
    certificate_der = _certificate_der(bundle)
    try:
        certificate = x509.load_der_x509_certificate(certificate_der)
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid signing certificate") from exc

    try:
        extension = certificate.extensions.get_extension_for_oid(RUN_INVOCATION_OID)
    except x509.ExtensionNotFound as exc:
        raise ValueError("missing Fulcio run invocation OID") from exc

    if not isinstance(extension.value, x509.UnrecognizedExtension):
        raise ValueError("unexpected run invocation extension type")
    actual_uri = der_utf8_string(extension.value.value)
    expected_uri = f"https://github.com/{repository}/actions/runs/{run_id}/attempts/{attempt}"
    if actual_uri != expected_uri:
        raise ValueError("signing certificate run invocation mismatch")
    return {"status": "VERIFIED", "run_invocation_uri": actual_uri}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--run-id", type=int, required=True)
    parser.add_argument("--run-attempt", type=int, required=True)
    args = parser.parse_args()
    try:
        bundle = json.loads(args.bundle.read_text(encoding="utf-8"))
        result = verify(bundle, args.repository, args.run_id, args.run_attempt)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "BLOCKED", "reason": str(exc)}, sort_keys=True), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
