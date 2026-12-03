import base64
import datetime
import json
from pathlib import Path
import sys

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ObjectIdentifier

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.verify_run_invocation import (
    RUN_INVOCATION_OID,
    der_utf8_string,
    verify,
)

REPOSITORY = "krzysztofcieciwa07-ship-it/vantage"
RUN_ID = 40968975127
ATTEMPT = 1
RUN_URI = (
    f"https://github.com/{REPOSITORY}/actions/runs/{RUN_ID}/attempts/{ATTEMPT}"
)


def make_bundle(uri=RUN_URI, oid=RUN_INVOCATION_OID):
    signer = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic-fixture")])
    encoded = uri.encode("utf-8")
    if len(encoded) < 128:
        encoded = bytes([0x0C, len(encoded)]) + encoded
    else:
        encoded = bytes([0x0C, 0x81, len(encoded)]) + encoded
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(signer.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1))
        .not_valid_after(datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1))
        .add_extension(x509.UnrecognizedExtension(oid, encoded), critical=False)
        .sign(signer, hashes.SHA256())
    )
    der = certificate.public_bytes(x509.Encoding.DER) if hasattr(x509, "Encoding") else None
    if der is None:
        from cryptography.hazmat.primitives import serialization
        der = certificate.public_bytes(serialization.Encoding.DER)
    return {
        "verificationMaterial": {
            "certificate": {"rawBytes": base64.b64encode(der).decode("ascii")}
        }
    }


def test_exact_run_and_attempt_match():
    assert verify(make_bundle(), REPOSITORY, RUN_ID, ATTEMPT) == {
        "status": "VERIFIED",
        "run_invocation_uri": RUN_URI,
    }


@pytest.mark.parametrize(
    "run_id,attempt",
    [(RUN_ID + 1, ATTEMPT), (RUN_ID, ATTEMPT + 1), (0, 1), (RUN_ID, 0), (True, 1)],
)
def test_wrong_or_invalid_run_and_attempt_are_rejected(run_id, attempt):
    with pytest.raises(ValueError):
        verify(make_bundle(), REPOSITORY, run_id, attempt)


def test_missing_or_wrong_fulcio_extension_is_rejected():
    with pytest.raises(ValueError, match="missing Fulcio run invocation"):
        verify(
            make_bundle(oid=ObjectIdentifier("1.3.6.1.4.1.57264.1.22")),
            REPOSITORY,
            RUN_ID,
            ATTEMPT,
        )


def test_wrong_repository_is_rejected():
    with pytest.raises(ValueError, match="invalid expected repository"):
        verify(make_bundle(), "https://attacker.invalid", RUN_ID, ATTEMPT)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"garbage",
        b"\\x0c\\x03ab",
        b"\\x0c\\x81\\x01a",
        b"\\x0c\\x01ab",
    ],
)
def test_malformed_der_is_rejected(data):
    with pytest.raises(ValueError):
        der_utf8_string(data)


def test_invalid_or_ambiguous_certificate_material_is_rejected():
    with pytest.raises(ValueError, match="missing signing certificate"):
        verify({"verificationMaterial": {}}, REPOSITORY, RUN_ID, ATTEMPT)
    with pytest.raises(ValueError, match="invalid signing certificate encoding"):
        verify(
            {"verificationMaterial": {"certificate": {"rawBytes": "not-base64!"}}},
            REPOSITORY,
            RUN_ID,
            ATTEMPT,
        )
    with pytest.raises(ValueError, match="ambiguous signing certificates"):
        verify(
            {
                "verificationMaterial": {
                    "certificate": {"rawBytes": "YQ=="},
                    "x509CertificateChain": {
                        "certificates": [{"rawBytes": "Yg=="}]
                    },
                }
            },
            REPOSITORY,
            RUN_ID,
            ATTEMPT,
        )


def test_non_object_bundle_is_rejected():
    with pytest.raises(ValueError, match="Sigstore bundle must be an object"):
        verify([], REPOSITORY, RUN_ID, ATTEMPT)
