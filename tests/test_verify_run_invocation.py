from __future__ import annotations

import base64
import subprocess

import pytest

from tools.verify_run_invocation import verify

REPO = "krzysztofcieciwa07-ship-it/vantage"


def make_bundle(repo: str, run_id: int, attempt: int) -> dict:
    key = subprocess.run(
        ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout"],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5,
    ).stdout
    cert = subprocess.run(
        [
            "openssl", "req", "-new", "-x509", "-key", "/dev/stdin",
            "-outform", "DER", "-days", "1", "-subj", "/CN=test",
            "-addext",
            f"subjectAltName=URI:https://github.com/{repo}/.github/workflows/verify.yml@refs/pull/1/merge",
            "-addext",
            f"1.3.6.1.4.1.57264.1.21=URI:https://github.com/{repo}/actions/runs/{run_id}/attempts/{attempt}",
        ],
        input=key, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=True, timeout=10,
    ).stdout
    return {
        "verificationMaterial": {
            "certificate": {"rawBytes": base64.b64encode(cert).decode("ascii")}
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
