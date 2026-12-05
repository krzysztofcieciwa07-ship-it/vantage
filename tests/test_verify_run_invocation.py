from __future__ import annotations

import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from tools.verify_run_invocation import _decode_fulcio_extension, verify

REPO = "krzysztofcieciwa07-ship-it/vantage"
RUN_INVOCATION_OID = "1.3.6.1.4.1.57264.1.21"


def make_bundle(repo: str, run_id: int, attempt: int, extension_oid: str = RUN_INVOCATION_OID) -> dict:
    # Keep the generated private key inside a private temporary directory.
    # OpenSSL cannot read a key, CSR and extension config from one stdin stream.
    with tempfile.TemporaryDirectory(prefix="vantage-cert-test-") as directory:
        temp_dir = Path(directory)
        config_path = temp_dir / "openssl.cnf"
        key_path = temp_dir / "test-key.pem"
        cert_path = temp_dir / "test-cert.der"
        config_path.write_text(
            "[req]\n"
            "prompt = no\n"
            "distinguished_name = distinguished_name\n"
            "x509_extensions = v3_extensions\n"
            "[distinguished_name]\n"
            "CN = Vantage run invocation test\n"
            "[v3_extensions]\n"
            f"subjectAltName = URI:https://github.com/{repo}/.github/workflows/verify.yml@refs/pull/1/merge\n"
            f"{RUN_INVOCATION_OID} = ASN1:UTF8String:https://github.com/{repo}/actions/runs/{run_id}/attempts/{attempt}\n",
            encoding="utf-8",
        )
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "ec",
                "-pkeyopt", "ec_paramgen_curve:prime256v1",
                "-nodes",
                "-keyout", str(key_path),
                "-out", str(cert_path),
                "-outform", "DER",
                "-days", "1",
                "-config", str(config_path),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        cert_der = cert_path.read_bytes()

    return {
        "verificationMaterial": {
            "certificate": {"rawBytes": base64.b64encode(cert_der).decode("ascii")}
        }
    }


def test_v03_bundle_rawbytes_certificate_matches_exact_run_invocation():
    verify(make_bundle(REPO, 12345, 2), REPO, 12345, 2)


@pytest.mark.parametrize("repository,run_id,attempt", [
    ("attacker/repo", 12345, 2),
    (REPO, 12346, 2),
    (REPO, 12345, 3),
    ("../vantage", 12345, 2),
    (REPO, True, 2),
    (REPO, 12345, False),
])
def test_mismatched_run_invocation_is_rejected(repository, run_id, attempt):
    with pytest.raises(ValueError):
        verify(make_bundle(REPO, 12345, 2), repository, run_id, attempt)


def test_missing_certificate_is_rejected():
    with pytest.raises(ValueError):
        verify({}, REPO, 12345, 2)


def test_missing_rawbytes_is_rejected():
    with pytest.raises(ValueError):
        verify({"verificationMaterial": {"certificate": {}}}, REPO, 12345, 2)


@pytest.mark.parametrize("raw_bytes", ["not-base64", ""])
def test_malformed_rawbytes_is_rejected(raw_bytes):
    with pytest.raises(ValueError):
        verify(
            {"verificationMaterial": {"certificate": {"rawBytes": raw_bytes}}},
            REPO,
            12345,
            2,
        )

def test_cli_accepts_exact_run_invocation(tmp_path):
    bundle_path = tmp_path / "bundle.json"
    bundle_path.write_text(
        json.dumps(make_bundle(REPO, 12345, 2)),
        encoding="utf-8",
    )
    helper_path = Path(__file__).resolve().parents[1] / "tools" / "verify_run_invocation.py"
    result = subprocess.run(
        [
            sys.executable,
            str(helper_path),
            "--bundle", str(bundle_path),
            "--repository", REPO,
            "--run-id", "12345",
            "--run-attempt", "2",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "RUN_INVOCATION: PASS" in result.stdout.decode("utf-8", "replace")



def test_verify_workflow_checks_real_run_invocation_after_cosign():
    workflow_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "verify.yml"
    workflow = workflow_path.read_text(encoding="utf-8")
    signature_check = workflow.index("cosign verify-blob provenance/anchor.json")
    invocation_check = workflow.index("python tools/verify_run_invocation.py")
    evidence_upload = workflow.index("      - name: Upload verification evidence")
    assert signature_check < invocation_check < evidence_upload
    assert '--run-id "$GITHUB_RUN_ID"' in workflow
    assert '--run-attempt "$GITHUB_RUN_ATTEMPT"' in workflow

    
def test_ambiguous_certificate_representations_are_rejected():
    bundle = make_bundle(REPO, 12345, 2)
    bundle["verificationMaterial"]["x509CertificateChain"] = {
        "certificates": [{"rawBytes": base64.b64encode(b"different").decode("ascii")}]
    }
    with pytest.raises(ValueError, match="ambiguous or unsupported certificate material"):
        verify(bundle, REPO, 12345, 2)


@pytest.mark.parametrize(
    "extension_der",
    [
        b"",
        b"garbage",
        b"\x13\x01x",
        b"\x0c\x03ab",
        b"\x0c\x80abc",
        b"\x0c\x81\x01a",
        b"\x0c\x01ab",
        b"\x0c\x01\xff",
        b"\x0c\x03a\\nb",
    ],
)
def test_malformed_or_noncanonical_fulcio_der_is_rejected(extension_der):
    with pytest.raises(ValueError):
        _decode_fulcio_extension(extension_der)


def test_wrong_run_invocation_oid_is_rejected():
    wrong_oid = "1.3.6.1.4.1.57264.1.22"
    with pytest.raises(ValueError, match="missing or ambiguous Fulcio Run Invocation URI extension"):
        verify(make_bundle(REPO, 12345, 2, wrong_oid), REPO, 12345, 2)


def test_non_object_sigstore_bundle_is_rejected():
    with pytest.raises(ValueError, match="Sigstore bundle must be an object"):
        verify([], REPO, 12345, 2)
