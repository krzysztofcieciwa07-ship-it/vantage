from __future__ import annotations

import copy
import pytest

from tools.verify_run_invocation import verify


def valid_bundle():
    return {
        "verificationMaterial": {
            "certificate": {
                "extensions": {
                    "1.3.6.1.4.1.57264.1.21":
                        "https://github.com/krzysztofcieciwa07-ship-it/vantage/actions/runs/12345/attempts/2"
                }
            }
        }
    }


def test_exact_run_invocation_matches_repository_id_and_attempt():
    verify(valid_bundle(), "krzysztofcieciwa07-ship-it/vantage", 12345, 2)


@pytest.mark.parametrize("repository,run_id,attempt", [
    ("attacker/repo", 12345, 2),
    ("krzysztofcieciwa07-ship-it/vantage", 12346, 2),
    ("krzysztofcieciwa07-ship-it/vantage", 12345, 3),
    ("../vantage", 12345, 2),
    ("krzysztofcieciwa07-ship-it/vantage", True, 2),
    ("krzysztofcieciwa07-ship-it/vantage", 12345, False),
])
def test_mismatched_run_invocation_is_rejected(repository, run_id, attempt):
    with pytest.raises(ValueError):
        verify(valid_bundle(), repository, run_id, attempt)


def test_missing_extension_is_rejected():
    with pytest.raises(ValueError):
        verify({"verificationMaterial": {"certificate": {"extensions": {}}}},
               "krzysztofcieciwa07-ship-it/vantage", 12345, 2)
