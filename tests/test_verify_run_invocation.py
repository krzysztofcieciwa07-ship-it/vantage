import base64
import datetime
import json
from pathlib import Path
import sys

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID, ObjectIdentifier

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.verify_run_invocation import verify, der_utf8_string, RUN_INVOCATION_OID

REPO = "krzysztofcieciwa07-ship-it/vantage"
RUN_ID = 40968975127
ATTEMPT = 2
URI = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{ATTEMPT}"


def encode_der_utf8(value):
    raw = value.encode("utf-8")
    length = len(raw)
    if length < 128:
        return bytes([0x0C, length]) + raw
    encoded_length = length.to_bytes((length.bit_length() + 7) // 8, "big")
    return bytes([0x0C, 0x80 | len(encoded_length)]) + encoded_length + raw


def make_bundle(uri=URI, oid=RUN_INVOCATION_OID):
    signer = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic-fixture")])
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(signer.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(hours=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.UnrecognizedExtension(oid, encode_der_utf8(uri)), critical=False)
        .sign(signer, hashes.SHA256())
    )
    der = cert.public_bytes(serialization.Encoding.DER)
    return {"verificationMaterial": {"certificate": {"rawBytes": base64.b64encode(der).decode("ascii")}}}


def test_exact_fulcio_run_and_attempt_are_verified():
    assert verify(make_bundle(), REPO, RUN_ID, ATTEMPT) == {
        "status": "VERIFIED",
        "run_invocation_uri": URI,
    }


def test_wrong_run_or_attempt_is_blocked():
    for run_id, attempt in ((RUN_ID + 1, ATTEMPT), (RUN_ID, ATTEMPT + 1)):
        with pytest.raises(ValueError, match="run invocation mismatch"):
            verify(make_bundle(), REPO, run_id, attempt)


def test_missing_or_mislabelled_extension_is_blocked():
    wrong_oid = ObjectIdentifier("1.3.6.1.4.1.57264.1.22")
    with pytest.raises(ValueError, match="missing Fulcio run invocation"):
        verify(make_bundle(oid=wrong_oid), REPO, RUN_ID, ATTEMPT)
    with pytest.raises(ValueError, match="missing signing certificate"):
        verify({"verificationMaterial": {}}, REPO, RUN_ID, ATTEMPT)


def test_invalid_der_and_certificate_material_are_blocked():
    for value in (b"", b"garbage", bytes([0x0C, 3, 97, 98]), bytes([0x0C, 0x81, 1, 97]), bytes([0x0C, 1, 97, 98])):
        with pytest.raises(ValueError):
            der_utf8_string(value)
    with pytest.raises(ValueError, match="invalid signing certificate encoding"):
        verify({"verificationMaterial": {"certificate": {"rawBytes": "not-base64!"}}}, REPO, RUN_ID, ATTEMPT)
    with pytest.raises(ValueError, match="invalid expected repository"):
        verify(make_bundle(), "https://attacker.invalid", RUN_ID, ATTEMPT)


def test_ambiguous_certificate_material_is_blocked():
    bundle = make_bundle()
    bundle["verificationMaterial"]["x509CertificateChain"] = {
        "certificates": [{"rawBytes": base64.b64encode(b"different").decode("ascii")}]
    }
    with pytest.raises(ValueError, match="ambiguous signing certificates"):
        verify(bundle, REPO, RUN_ID, ATTEMPT)
