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

REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
POSITIVE_INT_RE = re.compile(r"[1-9][0-9]*\Z")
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
    if "x509CertificateChain" in material:
        raise ValueError("ambiguous or unsupported certificate material")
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


def _decode_fulcio_extension(extension_der: bytes) -> str:
    """Decode the Fulcio Run Invocation extension's DER UTF8String value."""
    if len(extension_der) < 2 or extension_der[0] != 0x0C:
        raise ValueError("Run Invocation extension is not a DER UTF8String")

    first_length = extension_der[1]
    if first_length < 0x80:
        content_length = first_length
        content_offset = 2
    else:
        length_octets = first_length & 0x7F
        if length_octets == 0 or length_octets > 4 or len(extension_der) < 2 + length_octets:
            raise ValueError("Run Invocation extension has an invalid DER length")
        if extension_der[2] == 0:
            raise ValueError("Run Invocation extension has a non-canonical DER length")
        content_length = int.from_bytes(extension_der[2:2 + length_octets], "big")
        content_offset = 2 + length_octets
        if content_length < 0x80 or content_length < 256 ** (length_octets - 1):
            raise ValueError("Run Invocation extension has a non-canonical DER length")

    if content_offset + content_length != len(extension_der):
        raise ValueError("Run Invocation extension length does not match its DER payload")

    try:
        uri = extension_der[content_offset:].decode("utf-8", "strict")
    except UnicodeDecodeError as exc:
        raise ValueError("Run Invocation extension is not valid UTF-8") from exc
    if not uri or "\n" in uri or "\r" in uri:
        raise ValueError("Run Invocation URI is malformed")
    return uri


def _extract_run_invocation_uri(certificate_der: bytes) -> str:
    # Fulcio's private Run Invocation extension is encoded as an ASN.1
    # UTF8String inside the X.509 extension OCTET STRING. OpenSSL's x509
    # extension renderer does not recognize this private OID, so inspect ASN.1.
    try:
        result = subprocess.run(
            ["openssl", "asn1parse", "-inform", "DER", "-i"],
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

    try:
        lines = result.stdout.decode("ascii", "strict").splitlines()
    except UnicodeDecodeError as exc:
        raise ValueError("OpenSSL returned invalid ASN.1 output") from exc

    oid_pattern = re.compile(
        r"^\s*[0-9]+:d=(?P<depth>[0-9]+)\s+hl=[0-9]+\s+l=\s*[0-9]+\s+"
        r"prim:\s+OBJECT\s+:" + re.escape(RUN_INVOCATION_OID) + r"\s*$"
    )
    boolean_pattern = re.compile(
        r"^\s*[0-9]+:d=(?P<depth>[0-9]+)\s+hl=[0-9]+\s+l=\s*[0-9]+\s+"
        r"prim:\s+BOOLEAN\s+:\s*(?:TRUE|FALSE)\s*$"
    )
    octet_pattern = re.compile(
        r"^\s*[0-9]+:d=(?P<depth>[0-9]+)\s+hl=[0-9]+\s+l=\s*[0-9]+\s+"
        r"prim:\s+OCTET STRING\s+\[HEX DUMP\]:(?P<hex>[0-9A-Fa-f]+)\s*$"
    )

    matches = [
        (index, match)
        for index, line in enumerate(lines)
        if (match := oid_pattern.match(line)) is not None
    ]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous Fulcio Run Invocation URI extension")

    index, oid_match = matches[0]
    depth = oid_match.group("depth")
    value_index = index + 1
    if value_index < len(lines):
        boolean_match = boolean_pattern.match(lines[value_index])
        if boolean_match is not None:
            if boolean_match.group("depth") != depth:
                raise ValueError("invalid Run Invocation extension structure")
            value_index += 1

    if value_index >= len(lines):
        raise ValueError("missing Run Invocation extension value")
    octet_match = octet_pattern.match(lines[value_index])
    if octet_match is None or octet_match.group("depth") != depth:
        raise ValueError("invalid Run Invocation extension value")

    try:
        extension_der = bytes.fromhex(octet_match.group("hex"))
    except ValueError as exc:
        raise ValueError("invalid Run Invocation extension encoding") from exc
    return _decode_fulcio_extension(extension_der)


def verify(bundle: dict[str, Any], repository: str, run_id: int, run_attempt: int) -> None:
    if not isinstance(bundle, dict):
        raise ValueError("Sigstore bundle must be an object")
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
        parser.exit(1, f"BLOCKED: {exc}\n")
    print("RUN_INVOCATION: PASS")


if __name__ == "__main__":
    main()
