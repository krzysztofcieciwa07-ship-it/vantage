from __future__ import annotations

import copy
import pytest

from tools.provenance_identity import resolve

REPO = "krzysztofcieciwa07-ship-it/vantage"


def valid_main_event(event_type="push", branch="main"):
    return {
        "repository": {"full_name": REPO},
        "workflow": {"id": 362293558, "name": "Vantage Verify", "path": ".github/workflows/verify.yml"},
        "workflow_run": {
            "id": 9001,
            "run_attempt": 2,
            "workflow_id": 362293558,
            "name": "Vantage Verify",
            "path": ".github/workflows/verify.yml",
            "status": "completed",
            "conclusion": "success",
            "head_sha": "a" * 40,
            "event": event_type,
            "head_branch": branch,
            "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO},
        },
    }


def test_main_push_identity_is_bound_to_commit_run_and_attempt():
    result = resolve(valid_main_event(), REPO)
    assert result["EXPECTED_IDENTITY"].endswith("@refs/heads/main")
    assert result["EXPECTED_COMMIT"] == "a" * 40
    assert result["EXPECTED_RUN_ID"] == "9001"
    assert result["EXPECTED_RUN_ATTEMPT"] == "2"


def test_workflow_dispatch_on_main_is_eligible():
    result = resolve(valid_main_event(event_type="workflow_dispatch"), REPO)
    assert result["EXPECTED_IDENTITY"].endswith("@refs/heads/main")


def test_pull_request_runs_are_never_independently_eligible():
    event = valid_main_event(event_type="pull_request")
    event["workflow_run"]["pull_requests"] = [{"number": 44}]
    with pytest.raises(ValueError, match="only direct default-branch runs"):
        resolve(event, REPO)


@pytest.mark.parametrize("mutate", [
    lambda e: e["workflow_run"].update(conclusion="failure"),
    lambda e: e["workflow_run"].update(status="in_progress"),
    lambda e: e["workflow_run"].update(head_sha="bad"),
    lambda e: e["workflow_run"].update(id=True),
    lambda e: e["workflow_run"].update(run_attempt=0),
    lambda e: e["workflow"].update(path=".github/workflows/other.yml"),
    lambda e: e["workflow"].update(id=1),
    lambda e: e["workflow_run"].update(workflow_id=1),
    lambda e: e["workflow_run"].update(repository={"full_name": "attacker/fork"}),
    lambda e: e["workflow_run"].update(head_repository={"full_name": "attacker/fork"}),
])
def test_invalid_or_untrusted_main_events_fail_closed(mutate):
    event = valid_main_event()
    mutate(event)
    with pytest.raises(ValueError):
        resolve(event, REPO)


def test_wrong_trigger_repository_fails_closed():
    with pytest.raises(ValueError):
        resolve(valid_main_event(), "attacker/repo")


def test_non_main_push_fails_closed():
    with pytest.raises(ValueError, match="only main-branch direct runs"):
        resolve(valid_main_event(branch="attacker-branch"), REPO)


def test_missing_head_repository_fails_closed():
    event = valid_main_event()
    event["workflow_run"].pop("head_repository")
    with pytest.raises(ValueError, match="main-branch source repository mismatch"):
        resolve(event, REPO)


def test_unsupported_source_event_fails_closed():
    with pytest.raises(ValueError, match="only direct default-branch runs"):
        resolve(valid_main_event(event_type="schedule"), REPO)
